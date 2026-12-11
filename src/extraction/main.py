"""
The extraction container: file in, extracted fields out. Nothing stored.

    POST /v1/extract     multipart/form-data, X-Engine-Key: <ENGINE__KEY>
        file          the document
        doc_type      "invoice"
        page_count    pages, as the app counted them at upload
        document_id   for logs only
        options       JSON object: {"products": [...], "excluded_pans": [...]}
    200  the extraction outcome (src/extraction/models/outcome.py, outcome_to_dict)

    GET  /health         which engines are configured

Engine choice happens here: light-ocr + rules first, Gemini when they fail
(src/extraction/extract.py). The app container (src/accounts) owns users,
files and records, and calls this service from its job worker.

    uvicorn src.extraction.main:app --port 8002
"""

from __future__ import annotations

from src.common.logs import setup_logging

setup_logging()

import asyncio  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import secrets  # noqa: E402
import time  # noqa: E402
from typing import Annotated, Any  # noqa: E402

from fastapi import Depends, FastAPI, File, Form, Header, UploadFile  # noqa: E402

from src.common.config import (  # noqa: E402
    Environment,
    Settings,
    get_settings,
)
from src.common.context import RequestContext, RequestContextMiddleware  # noqa: E402
from src.common.errors import (  # noqa: E402
    BadRequestError,
    UnauthorizedError,
    UnprocessableError,
    register_exception_handlers,
)
from src.common.memory import release_memory  # noqa: E402
from src.extraction.doc_types import configured_engine_names, get_document_type, get_extractor  # noqa: E402
from src.extraction.models.outcome import EngineRequest, outcome_to_dict  # noqa: E402

logger = logging.getLogger(__name__)


def create_engine_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    slots = asyncio.Semaphore(max(1, settings.engine.concurrency))
    expected_key = settings.engine.key.get_secret_value() if settings.engine.key else None
    if expected_key is None and settings.app.environment in (Environment.STAGING, Environment.PRODUCTION):
        raise RuntimeError("ENGINE__KEY must be set: the app container sends it on every extraction call")

    app = FastAPI(title=f"{settings.app.name} extraction", version=settings.app.version, docs_url="/docs")
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    def require_key(x_engine_key: Annotated[str | None, Header()] = None) -> None:
        if expected_key and not (x_engine_key and secrets.compare_digest(x_engine_key, expected_key)):
            raise UnauthorizedError("Missing or wrong X-Engine-Key.")

    @app.get("/health", tags=["Health"])
    async def health() -> dict[str, Any]:
        return {"status": "ok", "engines": configured_engine_names(settings)}

    @app.post("/v1/extract", dependencies=[Depends(require_key)], tags=["Extraction"])
    async def extract(
        file: Annotated[UploadFile, File()],
        doc_type: Annotated[str, Form()] = "invoice",
        page_count: Annotated[int, Form()] = 1,
        document_id: Annotated[str, Form()] = "",
        options: Annotated[str, Form()] = "{}",
    ) -> dict[str, Any]:
        try:
            get_document_type(doc_type)
        except LookupError as exc:
            raise UnprocessableError(f"Unknown doc_type '{doc_type}'.") from exc
        try:
            parsed = json.loads(options or "{}")
        except ValueError as exc:
            raise BadRequestError("options must be a JSON object.") from exc
        if not isinstance(parsed, dict):
            raise BadRequestError("options must be a JSON object.")
        data = await file.read()
        RequestContext.set_function_type(f"{doc_type.upper()}-EXTRACT")
        request = EngineRequest(
            document_id=document_id or "unknown",
            doc_type=doc_type,
            file_bytes=data,
            mime_type=file.content_type or "application/octet-stream",
            page_count=page_count,
            options=parsed,
        )
        del data
        waited = time.monotonic()
        async with slots:
            started = time.monotonic()
            try:
                outcome = await get_extractor(doc_type, settings).extract(request)
            finally:
                del request
                release_memory()
        logger.info(
            "Extracted | document=%s | status=%s | engine=%s | queued_ms=%d | ms=%d",
            document_id,
            outcome.status,
            outcome.engine,
            (started - waited) * 1000,
            (time.monotonic() - started) * 1000,
        )
        return outcome_to_dict(outcome)

    return app


app = create_engine_app()
