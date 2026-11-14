"""
arq worker entry point:  arq src.workers.worker.WorkerSettings

The worker opens the same Resources as the API. Each job runs inside its own
RequestContext, so log lines from a job carry req=/tenant=/fn= exactly like
an HTTP request.

Tasks:
    extract_document(tenant_id, document_id)   one extraction, any document type
    deliver_webhook(tenant_id, delivery_id)    one webhook delivery attempt
    ping()                                     queue smoke test
    retention (cron, daily 02:30 UTC)          RETENTION__DELETE_SOURCE_AFTER_DAYS
"""

from __future__ import annotations

from src.logging_config import setup_logging

setup_logging()

import logging  # noqa: E402
from typing import Any, ClassVar  # noqa: E402

from arq import cron  # noqa: E402

from src.common.config.settings import get_settings  # noqa: E402
from src.common.context.request_context import RequestContext  # noqa: E402
from src.common.queue.redis_queue import arq_redis_settings  # noqa: E402
from src.common.resources import Resources  # noqa: E402
from src.document_types import load_document_types  # noqa: E402
from src.documents.services.retention import apply_retention  # noqa: E402
from src.extraction.api.routes import build_extraction_service  # noqa: E402
from src.webhooks.api.routes import build_webhook_service  # noqa: E402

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
    if _settings.metrics.enabled and _settings.metrics.worker_port:
        from prometheus_client import start_http_server

        start_http_server(_settings.metrics.worker_port)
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


async def extract_document(
    ctx: dict[str, Any], tenant_id: str, document_id: str, trace_id: str | None = None
) -> str | None:
    RequestContext.set_trace_id(trace_id)
    RequestContext.set_tenant_id(tenant_id)
    service = build_extraction_service(ctx["resources"])
    return await service.run(tenant_id, document_id)


async def deliver_webhook(
    ctx: dict[str, Any], tenant_id: str, delivery_id: str, trace_id: str | None = None
) -> str | None:
    RequestContext.set_trace_id(trace_id)
    RequestContext.set_tenant_id(tenant_id)
    RequestContext.set_function_type("WEBHOOK-DELIVERY")
    return await build_webhook_service(ctx["resources"]).deliver(tenant_id, delivery_id)


async def retention(ctx: dict[str, Any]) -> int:
    RequestContext.set_function_type("RETENTION")
    resources: Resources = ctx["resources"]
    return await apply_retention(resources.mongo.database, resources.storage, resources.settings.retention)


async def ping(ctx: dict[str, Any]) -> str:
    """Smoke-test task: proves the queue round trip works."""
    logger.info("ping task ran")
    return "pong"


class WorkerSettings:
    functions: ClassVar[list[Any]] = [extract_document, deliver_webhook, ping]
    cron_jobs: ClassVar[list[Any]] = [cron(retention, hour=2, minute=30, run_at_startup=False, unique=True)]
    on_startup = startup
    on_shutdown = shutdown
    on_job_start = on_job_start
    on_job_end = on_job_end
    redis_settings = arq_redis_settings(_settings.redis)
    queue_name = _settings.redis.queue_name
    max_jobs = _settings.worker.max_jobs
    job_timeout = _settings.worker.job_timeout_seconds
    max_tries = _settings.worker.max_tries
