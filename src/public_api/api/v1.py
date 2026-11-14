"""
Public developer API, version 1, mounted at /api/public/v1 as its own app so
it has its own OpenAPI document and docs (also in production):

    /api/public/v1/docs            interactive docs
    /api/public/v1/openapi.json

Routes (API key: `X-API-Key: ep_...`):

    POST /extractions              upload a file and start extracting it, one call
    GET  /extractions              recent extractions, newest first
    GET  /extractions/{id}         poll status; the result once completed
    GET  /extractions/{id}/export  ?format=json|csv|xlsx

POST accepts an `Idempotency-Key` header: retrying with the same key returns
the first response instead of starting again. Uploading the same file twice
also never extracts (or bills) it twice.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse

from src.account.dependencies import CurrentApiKey, ResourcesDep
from src.common.config.settings import Settings
from src.common.errors.exceptions import NotFoundError, register_exception_handlers
from src.common.resources import Resources
from src.documents.api.router_factory import get_document_service
from src.documents.repositories.document_repository import DocumentRepository
from src.documents.services.document_service import DocumentService
from src.extraction.api.routes import build_extraction_service
from src.extraction.models.public import PublicExtraction
from src.extraction.repositories.extraction_repository import ExtractionRepository
from src.extraction.services.export import MEDIA_TYPES, ExportFormat
from src.public_api.idempotency import IdempotencyRepository, check_key
from src.public_api.service import PublicExtractionService

API_VERSION = "v1"

DESCRIPTION = """
Extract structured data from invoices and other business documents.

**Flow**

1. `POST /extractions` with the file. The response (202) carries the extraction `id`.
2. Either poll `GET /extractions/{id}` until `status` is `completed` or `failed`,
   or register a webhook in the dashboard and receive `extraction.completed` /
   `extraction.failed`.

Every field comes with a `confidence` between 0 and 1 and its `source`
(model, qr, checksum, derived, user).

**Webhooks** are signed: `X-Webhook-Signature: t=<unix time>,v1=<hex>` where the hex is
HMAC-SHA256 of `"<t>.<raw body>"` with your endpoint's secret. Reject timestamps older
than five minutes. `X-Webhook-Id` is the event id; use it to ignore repeats.

**Errors** use one shape: `{"error": {"code", "message", "request_id"}}`.
"""

router = APIRouter()


def get_public_service(
    resources: ResourcesDep, documents: Annotated[DocumentService, Depends(get_document_service)]
) -> PublicExtractionService:
    database = resources.mongo.database
    return PublicExtractionService(
        documents=documents,
        document_repository=DocumentRepository(database),
        extractions=build_extraction_service(resources),
        extraction_repository=ExtractionRepository(database),
    )


ServiceDep = Annotated[PublicExtractionService, Depends(get_public_service)]


@router.post(
    "/extractions",
    response_model=PublicExtraction,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload a document and extract it",
    responses={200: {"model": PublicExtraction, "description": "Same file already uploaded; its current state"}},
)
async def create_extraction(
    principal: CurrentApiKey,
    resources: ResourcesDep,
    service: ServiceDep,
    documents: Annotated[DocumentService, Depends(get_document_service)],
    file: Annotated[UploadFile, File(description="PDF, JPEG, PNG, GIF, WebP, BMP or TIFF")],
    doc_type: Annotated[str, Form(description="Document type")] = "invoice",
    template_id: Annotated[str | None, Form(description="Template to apply; your default when omitted")] = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Response:
    service.check_doc_type(doc_type)
    data = await documents.read_capped(file)

    if idempotency_key is None:
        resource, started = await service.create(principal, doc_type, data, file.filename, template_id)
        return _json(resource, started)

    key = check_key(idempotency_key)
    fingerprint = hashlib.sha256(
        f"{doc_type}\n{template_id or ''}\n".encode() + hashlib.sha256(data).digest()
    ).hexdigest()
    keys = IdempotencyRepository(resources.mongo.database)
    ttl = timedelta(hours=resources.settings.public_api.idempotency_ttl_hours)
    stored = await keys.reserve(principal.tenant_id, key, fingerprint, ttl)
    if stored is not None:
        return JSONResponse(stored["body"], status_code=stored["status_code"], headers={"Idempotent-Replayed": "true"})
    try:
        resource, started = await service.create(principal, doc_type, data, file.filename, template_id)
    except BaseException:
        await keys.release(principal.tenant_id, key)
        raise
    response = _json(resource, started)
    await keys.complete(principal.tenant_id, key, response.status_code, resource.model_dump(mode="json"))
    return response


@router.get("/extractions", summary="List extractions, newest first")
async def list_extractions(
    principal: CurrentApiKey,
    service: ServiceDep,
    doc_type: str = "invoice",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(description="next_cursor from the previous page")] = None,
) -> dict:
    service.check_doc_type(doc_type)
    items, next_cursor = await service.list(principal, doc_type, limit=limit, cursor=cursor, status=None)
    return {"items": [i.model_dump(mode="json") for i in items], "next_cursor": next_cursor}


@router.get("/extractions/{extraction_id}", response_model=PublicExtraction, summary="Status and result")
async def get_extraction(extraction_id: str, principal: CurrentApiKey, service: ServiceDep) -> PublicExtraction:
    return await service.get(principal, extraction_id)


@router.get(
    "/extractions/{extraction_id}/export",
    summary="Download the result as JSON, CSV or XLSX",
    response_class=Response,
    responses={200: {"content": {media: {} for media in MEDIA_TYPES.values()}}},
)
async def export_extraction(
    extraction_id: str,
    principal: CurrentApiKey,
    resources: ResourcesDep,
    export_format: Annotated[ExportFormat, Query(alias="format")] = ExportFormat.JSON,
) -> Response:
    document = await DocumentRepository(resources.mongo.database).get_any_type(principal.tenant_id, extraction_id)
    if document is None:
        raise NotFoundError("Extraction not found.")
    content, media_type, filename = await build_extraction_service(resources).export(
        principal, document["doc_type"], extraction_id, export_format
    )
    return Response(
        content=content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


def _json(resource: PublicExtraction, started: bool) -> JSONResponse:
    return JSONResponse(
        resource.model_dump(mode="json"), status_code=status.HTTP_202_ACCEPTED if started else status.HTTP_200_OK
    )


def build_public_v1_app(settings: Settings, resources: Resources) -> FastAPI:
    app = FastAPI(
        title=f"{settings.app.name} API",
        version=API_VERSION,
        description=DESCRIPTION,
        docs_url="/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    app.state.resources = resources
    register_exception_handlers(app)
    app.include_router(router, tags=["Extractions"])
    return app
