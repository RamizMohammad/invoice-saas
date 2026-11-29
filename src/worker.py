"""
arq worker entry point:  arq src.worker.WorkerSettings

The worker opens the same Resources as the API. Each job runs inside its own
RequestContext, so log lines from a job carry req=/fn= exactly like
an HTTP request.

Tasks:
    extract_document(document_id)   one extraction, any document type
    ping()                                     queue smoke test
    retention (cron, daily 02:30 UTC)          RETENTION__DELETE_SOURCE_AFTER_DAYS
    purge_idempotency_keys (cron, 03:00 UTC)  removes expired Idempotency-Key records
"""

from __future__ import annotations

from src.common.logging_config import setup_logging

setup_logging()

import logging  # noqa: E402
from typing import Any, ClassVar  # noqa: E402

from arq import cron  # noqa: E402

from src.api.idempotency import IdempotencyRepository  # noqa: E402
from src.common.config.settings import get_settings  # noqa: E402
from src.common.context.request_context import RequestContext  # noqa: E402
from src.common.memory import release_memory  # noqa: E402
from src.common.queue.redis_queue import arq_redis_settings  # noqa: E402
from src.common.resources import Resources  # noqa: E402
from src.document_types import load_document_types  # noqa: E402
from src.documents.repositories.document_repository import DocumentRepository  # noqa: E402
from src.documents.services.retention import apply_retention  # noqa: E402
from src.extraction.services.factory import build_extraction_service  # noqa: E402

load_document_types()

logger = logging.getLogger(__name__)

_settings = get_settings()


async def startup(ctx: dict[str, Any]) -> None:
    # The arq CLI applies its own logging config after this module is imported;
    # re-apply ours so worker lines share the API's format and context fields.
    setup_logging(force=True)
    resources = Resources.from_settings(_settings)
    await resources.open()
    ctx["resources"] = resources
    logger.info("Worker started | queue=%s", _settings.redis.queue_name)


async def shutdown(ctx: dict[str, Any]) -> None:
    resources: Resources | None = ctx.get("resources")
    if resources is not None:
        await resources.close()
    logger.info("Worker stopped")


async def on_job_start(ctx: dict[str, Any]) -> None:
    # A fresh id per job run (job ids share a prefix, so they read badly as req=).
    ctx["context_token"] = RequestContext.start()
    logger.debug("Job started | job=%s | try=%s", ctx.get("job_id"), ctx.get("job_try"))


async def on_job_end(ctx: dict[str, Any]) -> None:
    token = ctx.pop("context_token", None)
    if token is not None:
        RequestContext.end(token)
    release_memory()


async def extract_document(ctx: dict[str, Any], document_id: str, trace_id: str | None = None) -> str | None:
    RequestContext.set_trace_id(trace_id)
    return await build_extraction_service(ctx["resources"]).run(document_id)


async def retention(ctx: dict[str, Any]) -> int:
    RequestContext.set_function_type("RETENTION")
    resources: Resources = ctx["resources"]
    documents = DocumentRepository(resources.database)
    return await apply_retention(documents, resources.storage, resources.settings.retention)


async def purge_idempotency_keys(ctx: dict[str, Any]) -> int:
    RequestContext.set_function_type("IDEMPOTENCY-PURGE")
    removed = await IdempotencyRepository(ctx["resources"].database).purge_expired()
    logger.info("Expired idempotency keys purged | count=%d", removed)
    return removed


async def ping(ctx: dict[str, Any]) -> str:
    """Smoke-test task: proves the queue round trip works."""
    logger.info("ping task ran")
    return "pong"


class WorkerSettings:
    functions: ClassVar[list[Any]] = [extract_document, ping]
    cron_jobs: ClassVar[list[Any]] = [
        cron(retention, hour=2, minute=30, run_at_startup=False, unique=True),
        cron(purge_idempotency_keys, hour=3, minute=0, run_at_startup=False, unique=True),
    ]
    on_startup = startup
    on_shutdown = shutdown
    on_job_start = on_job_start
    on_job_end = on_job_end
    redis_settings = arq_redis_settings(_settings.redis)
    queue_name = _settings.redis.queue_name
    max_jobs = _settings.worker.max_jobs
    job_timeout = _settings.worker.job_timeout_seconds
    max_tries = _settings.worker.max_tries
