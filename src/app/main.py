"""
The app container: everything customer-facing, in one process.

    uvicorn src.app.main:app --host 0.0.0.0 --port 8001

    accounts app        public API: /api (the web panel on Vercel) and /v1 (API keys),
                        signup, members, keys, usage, payments
    documents API       mounted in-process (src/app/documents/api.py): uploads to and downloads from
                        PixelVault, extraction records, corrections, exports
    job worker          arq, in this process: takes each queued document from PixelVault
                        and sends it to the extraction container (ENGINE__URL)

The documents API keeps its own HTTP surface; the accounts app calls it through an
in-memory ASGI transport, so nothing crosses the network between the two. The
worker shares the documents API's database pool and storage client.

APP__RUN_WORKER=false runs the API alone (scale workers as separate processes with
`arq src.app.core.jobs.WorkerSettings`).
"""

from __future__ import annotations

from src.common.logs import setup_logging

setup_logging()

import asyncio  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

import httpx2  # noqa: E402
from arq.worker import Worker  # noqa: E402
from fastapi import FastAPI  # noqa: E402

from src.app.accounts.api import create_app as create_accounts_app  # noqa: E402
from src.app.accounts.settings import AccountsSettings, get_accounts_settings  # noqa: E402
from src.app.core.connections import AccountsResources, Resources  # noqa: E402
from src.app.documents.api import create_app as create_documents_app  # noqa: E402
from src.common.config import Settings, get_settings  # noqa: E402

logger = logging.getLogger(__name__)
DOCUMENTS_BASE_URL = "http://documents.internal"


def _worker(settings: Settings, resources: Resources) -> Worker:
    from src.app.core.jobs import WorkerSettings
    from src.app.core.queue import arq_redis_settings

    return Worker(
        functions=WorkerSettings.functions,
        cron_jobs=WorkerSettings.cron_jobs,
        on_job_start=WorkerSettings.on_job_start,
        on_job_end=WorkerSettings.on_job_end,
        redis_settings=arq_redis_settings(settings.redis),
        queue_name=settings.redis.queue_name,
        max_jobs=settings.worker.max_jobs,
        job_timeout=settings.worker.job_timeout_seconds,
        max_tries=settings.worker.max_tries,
        ctx={"resources": resources},
        handle_signals=False,  # uvicorn owns SIGTERM; the lifespan stops the worker
    )


def create_app(
    settings: Settings | None = None,
    accounts_settings: AccountsSettings | None = None,
    *,
    run_worker: bool | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    accounts_settings = accounts_settings or get_accounts_settings()
    if run_worker is None:
        run_worker = os.environ.get("APP__RUN_WORKER", "true").lower() not in ("0", "false", "no")

    resources = Resources.from_settings(settings)
    documents_app = create_documents_app(settings, resources)
    # The documents API checks API__KEY on every call; the in-process client sends it.
    if settings.api.key is not None:
        accounts_settings.extraction.api_key = settings.api.key
    accounts_settings.extraction.url = DOCUMENTS_BASE_URL
    accounts_resources = AccountsResources.from_settings(
        accounts_settings,
        # raise_app_exceptions=False: a crash inside the documents API comes back as its own
        # 500 response (logged there with the traceback), not as an exception the client
        # would take for "unreachable".
        extraction_transport=httpx2.ASGITransport(documents_app, raise_app_exceptions=False),
    )
    accounts_app = create_accounts_app(accounts_settings, accounts_resources)
    accounts_lifespan = accounts_app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await resources.open()
        worker: Worker | None = None
        worker_task: asyncio.Task | None = None
        if run_worker:
            worker = _worker(settings, resources)
            worker_task = asyncio.create_task(worker.async_run(), name="arq-worker")
            logger.info("Job worker started in-process | queue=%s", settings.redis.queue_name)
        try:
            async with accounts_lifespan(app):
                yield
        finally:
            if worker is not None:
                await worker.close()
            if worker_task is not None:
                worker_task.cancel()
                await asyncio.gather(worker_task, return_exceptions=True)
            await resources.close()

    accounts_app.router.lifespan_context = lifespan
    accounts_app.state.documents_app = documents_app
    return accounts_app


app = create_app()
