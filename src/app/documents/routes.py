"""
Every route of the extraction API (FastAPI). Wired up in src/app/documents/api.py.

    GET    /health                      dependency health, no API key
    POST   /v1/extractions              upload a file (+ doc_type) and start extracting it -> 202
    GET    /v1/extractions              recent extractions, newest first (?ids=a,b,c for a batch)
    GET    /v1/extractions/{id}         status; the result once completed
    PATCH  /v1/extractions/{id}/fields  correct fields (keeps the model's value and an audit trail)
    POST   /v1/extractions/{id}/review  confirm the values as they are (marks it reviewed)
    GET    /v1/extractions/{id}/file    the uploaded file, to show beside the values
    GET    /v1/extractions/{id}/export  ?format=json|csv|xlsx
    DELETE /v1/extractions/{id}         delete the document, its file and its results
    GET    /v1/doc-types                supported document types and their fields

Every /v1 route needs `X-API-Key` when API__KEY is set (require_api_key).
Uploading the same file twice never extracts it twice, unless the upload says
`dedupe=false`.
"""

from __future__ import annotations

import hmac
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

from src.app.core.connections import Resources, get_resources
from src.app.core.db import Document
from src.app.documents.results import (
    MEDIA_TYPES,
    CorrectionRequest,
    ExportFormat,
    ExtractionService,
    PublicExtraction,
    PublicStatus,
    build_document_service,
    build_extraction_service,
    document_statuses,
)
from src.app.documents.status import DocumentStatus
from src.app.documents.upload import DocumentService, file_headers
from src.common.errors import BadRequestError, UnauthorizedError
from src.common.health import HealthService, HealthStatus
from src.extraction.doc_types import document_types, registered_doc_types
from src.extraction.utils.products import parse_products

logger = logging.getLogger(__name__)

health_router = APIRouter()  # /health, open
router = APIRouter()  # /v1, behind require_api_key


# --------------------------------------------------------------------------
# API key check and services
# --------------------------------------------------------------------------

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

ResourcesDep = Annotated[Resources, Depends(get_resources)]


async def require_api_key(resources: ResourcesDep, key: Annotated[str | None, Depends(_api_key_header)] = None) -> None:
    expected = resources.settings.api.key
    if expected is None:
        return
    if not key or not hmac.compare_digest(key.encode(), expected.get_secret_value().encode()):
        raise UnauthorizedError("A valid API key is required (X-API-Key header).")


def get_document_service(resources: ResourcesDep) -> DocumentService:
    return build_document_service(resources)


def get_extraction_service(resources: ResourcesDep) -> ExtractionService:
    return build_extraction_service(resources)


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
ExtractionServiceDep = Annotated[ExtractionService, Depends(get_extraction_service)]


# --------------------------------------------------------------------------
# GET /health
# --------------------------------------------------------------------------


class CheckResponse(BaseModel):
    status: HealthStatus
    latency_ms: float


class HealthResponse(BaseModel):
    status: HealthStatus
    version: str
    checks: dict[str, CheckResponse]


def get_health_service(resources: Annotated[Resources, Depends(get_resources)]) -> HealthService:
    return HealthService(
        checks={
            "database": resources.database.ping,
            "queue": resources.queue.ping,
            "storage": resources.storage.ping,
        },
        timeout_seconds=resources.settings.app.health_check_timeout,
    )


@health_router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "One or more dependencies are down"}},
    summary="Service health",
)
async def health(
    response: Response,
    service: Annotated[HealthService, Depends(get_health_service)],
    resources: Annotated[Resources, Depends(get_resources)],
) -> HealthResponse:
    report = await service.run()
    if report.status is not HealthStatus.OK:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status=report.status,
        version=resources.settings.app.version,
        checks={
            name: CheckResponse(status=result.status, latency_ms=result.latency_ms)
            for name, result in report.checks.items()
        },
    )


# --------------------------------------------------------------------------
# GET /v1/doc-types
# --------------------------------------------------------------------------


class DocTypeInfo(BaseModel):
    name: str
    label: str
    description: str
    mime_types: list[str]
    fields: list[str]
    line_items_key: str
    line_item_fields: list[str]


class DocTypeListResponse(BaseModel):
    items: list[DocTypeInfo]


@router.get("/doc-types", response_model=DocTypeListResponse, summary="Supported document types and their fields")
async def list_doc_types() -> DocTypeListResponse:
    return DocTypeListResponse(
        items=[
            DocTypeInfo(
                name=spec.name,
                label=spec.label,
                description=spec.description,
                mime_types=list(spec.mime_types),
                fields=spec.result_schema.field_paths(),
                line_items_key=spec.result_schema.line_items_key,
                line_item_fields=spec.result_schema.line_item_fields(),
            )
            for spec in document_types()
        ]
    )


# --------------------------------------------------------------------------
# /v1/extractions
# --------------------------------------------------------------------------


# A duplicate upload in one of these states is (re)queued; otherwise its current state is returned.
_START_FROM = (DocumentStatus.UPLOADED, DocumentStatus.FAILED)


MAX_IDS = 100


def _parse_ids(raw: str) -> list[str]:
    ids = [part.strip() for part in raw.split(",") if part.strip()]
    if len(ids) > MAX_IDS:
        raise BadRequestError(f"At most {MAX_IDS} ids per request.")
    return ids


def _check_doc_type(doc_type: str) -> str:
    if doc_type not in registered_doc_types():
        raise BadRequestError(f"Unknown document type '{doc_type}'.", details={"supported": registered_doc_types()})
    return doc_type


async def _resource(extractions: ExtractionService, document: Document) -> PublicExtraction:
    return PublicExtraction.build(document, await extractions.latest(document))


async def _create(
    documents: DocumentService,
    extractions: ExtractionService,
    doc_type: str,
    data: bytes,
    filename: str | None,
    dedupe: bool,
    options: dict[str, Any] | None = None,
) -> tuple[PublicExtraction, bool]:
    """Returns (resource, started). started is False for a duplicate already queued or extracted."""
    document, duplicate = await documents.upload(doc_type, data, filename, dedupe=dedupe)
    started = not duplicate or document["status"] in _START_FROM
    if started:
        document, _, already = await extractions.request(document, options)
        started = not already
    logger.info("Extraction created | document=%s | duplicate=%s | started=%s", document["id"], duplicate, started)
    return await _resource(extractions, document), started


def _json(resource: PublicExtraction, started: bool) -> JSONResponse:
    return JSONResponse(
        resource.model_dump(mode="json"), status_code=status.HTTP_202_ACCEPTED if started else status.HTTP_200_OK
    )


@router.post(
    "/extractions",
    response_model=PublicExtraction,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload a document and extract it",
    responses={200: {"model": PublicExtraction, "description": "Same file already uploaded; its current state"}},
)
async def create_extraction(
    resources: ResourcesDep,
    documents: DocumentServiceDep,
    extractions: ExtractionServiceDep,
    file: Annotated[UploadFile, File(description="PDF or image; Excel or CSV for some types")],
    doc_type: Annotated[str, Form(description="Document type, see GET /v1/doc-types")] = "invoice",
    dedupe: Annotated[
        bool, Form(description="Return the existing extraction for an identical file (default). false: always new.")
    ] = True,
    products: Annotated[
        str | None,
        Form(description="Optional JSON array of your PO/catalogue lines to match line items against (README)"),
    ] = None,
) -> Response:
    _check_doc_type(doc_type)
    options = {"products": parse_products(products)} if products else None
    data = await documents.read_capped(file)

    return _json(*await _create(documents, extractions, doc_type, data, file.filename, dedupe, options))


@router.get("/extractions", summary="List extractions, newest first")
async def list_extractions(
    documents: DocumentServiceDep,
    extractions: ExtractionServiceDep,
    doc_type: str | None = None,
    status_filter: Annotated[PublicStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(description="next_cursor from the previous page")] = None,
    ids: Annotated[str | None, Query(description=f"Only these ids, comma-separated (at most {MAX_IDS})")] = None,
) -> dict:
    if doc_type is not None:
        _check_doc_type(doc_type)
    statuses = document_statuses(status_filter) if status_filter else None
    id_list = _parse_ids(ids) if ids is not None else None
    items, next_cursor = await documents.list(
        limit=limit, doc_type=doc_type, cursor=cursor, status=statuses, ids=id_list
    )
    return {
        "items": [(await _resource(extractions, d)).model_dump(mode="json") for d in items],
        "next_cursor": next_cursor,
    }


@router.get("/extractions/{extraction_id}", response_model=PublicExtraction, summary="Status and result")
async def get_extraction(
    extraction_id: str, documents: DocumentServiceDep, extractions: ExtractionServiceDep
) -> PublicExtraction:
    return await _resource(extractions, await documents.get(extraction_id))


@router.patch("/extractions/{extraction_id}/fields", response_model=PublicExtraction, summary="Correct fields")
async def correct_fields(
    extraction_id: str, body: CorrectionRequest, documents: DocumentServiceDep, extractions: ExtractionServiceDep
) -> PublicExtraction:
    await extractions.correct(await documents.get(extraction_id), body)
    return await _resource(extractions, await documents.get(extraction_id))


@router.post("/extractions/{extraction_id}/review", response_model=PublicExtraction, summary="Confirm the values")
async def review_extraction(
    extraction_id: str, documents: DocumentServiceDep, extractions: ExtractionServiceDep
) -> PublicExtraction:
    await extractions.review(await documents.get(extraction_id))
    return await _resource(extractions, await documents.get(extraction_id))


@router.get("/extractions/{extraction_id}/file", summary="The uploaded file", response_class=Response)
async def extraction_file(extraction_id: str, documents: DocumentServiceDep) -> Response:
    data, media_type, filename = await documents.original(await documents.get(extraction_id))
    return Response(content=data, media_type=media_type, headers=file_headers(filename))


@router.get(
    "/extractions/{extraction_id}/export",
    summary="Download the result as JSON, CSV or XLSX",
    response_class=Response,
    responses={200: {"content": {media: {} for media in MEDIA_TYPES.values()}}},
)
async def export_extraction(
    extraction_id: str,
    documents: DocumentServiceDep,
    extractions: ExtractionServiceDep,
    export_format: Annotated[ExportFormat, Query(alias="format")] = ExportFormat.JSON,
) -> Response:
    content, media_type, filename = await extractions.export(await documents.get(extraction_id), export_format)
    return Response(
        content=content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.delete("/extractions/{extraction_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete")
async def delete_extraction(extraction_id: str, documents: DocumentServiceDep) -> Response:
    await documents.delete(extraction_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
