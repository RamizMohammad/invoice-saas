"""
Accounts app entry point, served on its own:

    uvicorn src.accounts.main:app --port 8001
"""

from __future__ import annotations

from src.common.logging_config import setup_logging

setup_logging()

import logging  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from src.accounts.api.health import router as health_router  # noqa: E402
from src.accounts.api.routes import account_router, auth_router  # noqa: E402
from src.accounts.repositories.indexes import ACCOUNTS_INDEXES  # noqa: E402
from src.accounts.resources import AccountsResources  # noqa: E402
from src.accounts.settings import AccountsSettings, get_accounts_settings  # noqa: E402
from src.common.db.indexes import ensure_indexes  # noqa: E402
from src.common.errors.exceptions import register_exception_handlers  # noqa: E402
from src.common.middleware.request_context import RequestContextMiddleware  # noqa: E402

logger = logging.getLogger(__name__)

DESCRIPTION = """
Sign up, log in, and manage the members of an account.

Send the access token as `Authorization: Bearer <access_token>`. It lasts 15
minutes; get a new one from `POST /api/auth/refresh`.

**Roles:** `owner` (one per account, created at signup), `admin`, `member`.
"""


def create_app(settings: AccountsSettings | None = None, resources: AccountsResources | None = None) -> FastAPI:
    settings = settings or get_accounts_settings()
    resources = resources or AccountsResources.from_settings(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("Starting %s %s | env=%s", settings.app.name, settings.app.version, settings.app.environment.value)
        await resources.open()
        app.state.resources = resources
        try:
            await ensure_indexes(resources.mongo.database, ACCOUNTS_INDEXES)
        except Exception:
            logger.exception("Could not ensure MongoDB indexes")
        try:
            yield
        finally:
            logger.info("Shutting down")
            await resources.close()

    app = FastAPI(
        title=settings.app.name,
        version=settings.app.version,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
    )
    app.state.resources = resources

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.app.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    app.include_router(health_router, tags=["Health"])
    app.include_router(auth_router, prefix="/api/auth", tags=["Auth"])
    app.include_router(account_router, prefix="/api", tags=["Account"])
    return app


app = create_app()
