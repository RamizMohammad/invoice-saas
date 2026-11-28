"""
Application entry point.

`create_app()` builds the FastAPI app; tests call it with their own Settings
and Resources. Module-level `app` is what uvicorn serves.
"""

from __future__ import annotations

# Configure central logging first, before any other import logs anything.
from src.common.logging_config import setup_logging

setup_logging()

import logging  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

from fastapi import Depends, FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from src.api.deps import require_api_key  # noqa: E402
from src.api.doc_types import router as doc_types_router  # noqa: E402
from src.api.extractions import router as extractions_router  # noqa: E402
from src.api.health import router as health_router  # noqa: E402
from src.common.config.settings import Settings, get_settings  # noqa: E402
from src.common.db.indexes import ensure_indexes  # noqa: E402
from src.common.errors.exceptions import register_exception_handlers  # noqa: E402
from src.common.middleware.request_context import RequestContextMiddleware  # noqa: E402
from src.common.resources import Resources  # noqa: E402
from src.db_indexes import ALL_INDEXES  # noqa: E402
from src.document_types import load_document_types  # noqa: E402

API_DESCRIPTION = """
Extract structured data from invoices, bank statements and payment advice.

1. `POST /v1/extractions` with the file and `doc_type`. The response (202) carries the extraction `id`.
2. Poll `GET /v1/extractions/{id}` until `status` is `completed` or `failed`.

Every field comes with a `confidence` between 0 and 1 and its `source`
(model, qr, checksum, derived, user). Send `X-API-Key` when the service has a key set.

**Errors** use one shape: `{"error": {"code", "message", "request_id"}}`.
"""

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
        description=API_DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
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
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    app.include_router(health_router, tags=["Health"])
    protected = [Depends(require_api_key)]
    app.include_router(extractions_router, prefix="/v1", tags=["Extractions"], dependencies=protected)
    app.include_router(doc_types_router, prefix="/v1", tags=["Document types"], dependencies=protected)

    return app


app = create_app()
