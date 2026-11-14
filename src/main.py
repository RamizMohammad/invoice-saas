"""
Application entry point.

`create_app()` builds the FastAPI app; tests call it with their own Settings
and Resources. Module-level `app` is what uvicorn serves.
"""

from __future__ import annotations

# Configure central logging first, before any other import logs anything.
from src.logging_config import setup_logging

setup_logging()

import logging  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from src.account.api.routes import account_router, auth_router  # noqa: E402
from src.admin.api.routes import router as admin_router  # noqa: E402
from src.billing.api.routes import billing_router, stripe_webhook_router, usage_router  # noqa: E402
from src.common.config.settings import Settings, get_settings  # noqa: E402
from src.common.db.indexes import ensure_indexes  # noqa: E402
from src.common.errors.exceptions import register_exception_handlers  # noqa: E402
from src.common.middleware.request_context import RequestContextMiddleware  # noqa: E402
from src.common.observability.metrics import MetricsMiddleware  # noqa: E402
from src.common.observability.routes import router as metrics_router  # noqa: E402
from src.common.resources import Resources  # noqa: E402
from src.db_indexes import ALL_INDEXES  # noqa: E402
from src.document_types import load_document_types  # noqa: E402
from src.extraction.api.doc_type_routes import router as doc_type_router  # noqa: E402
from src.extraction.api.routes import build_type_router  # noqa: E402
from src.extraction.registry import document_types  # noqa: E402
from src.public_api.api.health_routes import router as health_router  # noqa: E402
from src.public_api.api.v1 import build_public_v1_app  # noqa: E402
from src.templates.api.routes import router as template_router  # noqa: E402
from src.webhooks.api.routes import router as webhook_router  # noqa: E402

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, resources: Resources | None = None) -> FastAPI:
    load_document_types()
    settings = settings or get_settings()
    resources = resources or Resources.from_settings(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("Starting %s %s | env=%s", settings.app.name, settings.app.version, settings.app.environment.value)
        await resources.open()
        app.state.resources = resources
        try:
            await ensure_indexes(resources.mongo.database, ALL_INDEXES)
        except Exception:
            # Keep serving: /health reports Mongo as down, and the next boot retries.
            logger.exception("Could not ensure MongoDB indexes")
        try:
            yield
        finally:
            logger.info("Shutting down")
            await resources.close()

    app = FastAPI(
        title=settings.app.name,
        version=settings.app.version,
        lifespan=lifespan,
        docs_url=None if settings.app.is_production else "/docs",
        redoc_url=None if settings.app.is_production else "/redoc",
    )
    # Also set here so routes work when a test client skips the lifespan.
    app.state.resources = resources

    # Middleware runs outermost-last-added: request context wraps everything,
    # so CORS rejections and error responses still carry a request id.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.app.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    if settings.metrics.enabled:
        app.add_middleware(MetricsMiddleware)
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    app.include_router(health_router, prefix="/api/public", tags=["Public"])
    if settings.metrics.enabled:
        app.include_router(metrics_router)
    app.include_router(auth_router, prefix="/api/auth", tags=["Auth"])
    app.include_router(account_router, prefix="/api", tags=["Account"])
    app.include_router(doc_type_router, prefix="/api", tags=["Document types"])
    # One router per registered document type: /api/invoices, /api/bankdoc, ...
    for spec in document_types():
        app.include_router(build_type_router(spec), prefix=f"/api/{spec.slug}", tags=[spec.label])
    app.include_router(template_router, prefix="/api/templates", tags=["Templates"])
    app.include_router(webhook_router, prefix="/api/webhooks", tags=["Webhooks"])
    app.include_router(billing_router, prefix="/api/billing", tags=["Billing"])
    app.include_router(usage_router, prefix="/api", tags=["Billing"])
    app.include_router(stripe_webhook_router, prefix="/api/public/webhooks", tags=["Public"])
    app.include_router(admin_router, prefix="/api/admin", tags=["Admin"], include_in_schema=False)

    # The developer API is its own app: its own versioned OpenAPI document and docs.
    app.mount("/api/public/v1", build_public_v1_app(settings, resources))

    return app


app = create_app()
