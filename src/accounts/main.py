"""
Accounts app entry point, served on its own:

    alembic -n accounts upgrade head
    uvicorn src.accounts.main:app --port 8001
"""

from __future__ import annotations

from src.utils.logging_config import setup_logging

setup_logging()

import logging  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from src.accounts.api.billing import billing_router  # noqa: E402
from src.accounts.api.deps import get_api_key_caller, get_caller  # noqa: E402
from src.accounts.api.extractions import build_router  # noqa: E402
from src.accounts.api.health import router as health_router  # noqa: E402
from src.accounts.api.routes import account_router, auth_router  # noqa: E402
from src.accounts.resources import AccountsResources  # noqa: E402
from src.accounts.settings import AccountsSettings, get_accounts_settings  # noqa: E402
from src.utils.context import RequestContextMiddleware  # noqa: E402
from src.utils.errors import register_exception_handlers  # noqa: E402

logger = logging.getLogger(__name__)

DESCRIPTION = """
Sign up, log in, manage the members of an account, and work with the
account's extractions (forwarded to the extraction service).

**Dashboard** (`/api/...`): send the access token as `Authorization: Bearer
<access_token>`. It lasts 15 minutes; get a new one from `POST /api/auth/refresh`.

**Customer API** (`/v1/...`): send an API key as `X-API-Key: ep_...`. Owners and
admins create keys at `POST /api/api-keys`. Uploads count against the plan's
monthly document limit (`GET /v1/usage`); past it, uploads answer 402.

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
    app.include_router(billing_router, prefix="/api", tags=["Billing"])
    app.include_router(build_router(get_caller), prefix="/api", tags=["Extractions (dashboard)"])
    app.include_router(build_router(get_api_key_caller), prefix="/v1", tags=["Customer API"])
    return app


app = create_app()
