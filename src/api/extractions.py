"""
The extraction API, version 1. One resource per uploaded document:

    POST   /v1/extractions              upload a file (+ doc_type) and start extracting it -> 202
    GET    /v1/extractions              recent extractions, newest first (?ids=a,b,c for a batch)
    GET    /v1/extractions/{id}         status; the result once completed
    PATCH  /v1/extractions/{id}/fields  correct fields (keeps the engine's value and an audit trail)
    GET    /v1/extractions/{id}/export  ?format=json|csv|xlsx
    DELETE /v1/extractions/{id}         delete the document, its file and its results

POST accepts an `Idempotency-Key` header: retrying with the same key returns
the first response instead of starting again. Uploading the same file twice
also never extracts it twice, unless the upload says `dedupe=false`.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, File, Form, Header, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse

from src.api.deps import DocumentServiceDep, ExtractionServiceDep, ResourcesDep
from src.api.idempotency import IdempotencyRepository, check_key
from src.common.db.repository import Document
from src.common.errors.exceptions import BadRequestError
from src.documents.models.document import DocumentStatus
from src.documents.services.document_service import DocumentService
from src.extraction.doc_types import registered_doc_types
from src.extraction.models.public import PublicExtraction, PublicStatus, document_statuses
from src.extraction.services.corrections import CorrectionRequest
from src.extraction.services.export import MEDIA_TYPES, ExportFormat
from src.extraction.services.extraction_service import ExtractionService

logger = logging.getLogger(__name__)

router = APIRouter()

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
) -> tuple[PublicExtraction, bool]:
    """Returns (resource, started). started is False for a duplicate already queued or extracted."""
    document, duplicate = await documents.upload(doc_type, data, filename, dedupe=dedupe)
    started = not duplicate or document["status"] in _START_FROM
    if started:
        document, _, already = await extractions.request(document)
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
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Response:
    _check_doc_type(doc_type)
    data = await documents.read_capped(file)

    if idempotency_key is None:
        return _json(*await _create(documents, extractions, doc_type, data, file.filename, dedupe))

    key = check_key(idempotency_key)
    fingerprint = hashlib.sha256(f"{doc_type}\n{dedupe}\n".encode() + hashlib.sha256(data).digest()).hexdigest()
    keys = IdempotencyRepository(resources.database)
    ttl = timedelta(hours=resources.settings.api.idempotency_ttl_hours)
    stored = await keys.reserve(key, fingerprint, ttl)
    if stored is not None:
        return JSONResponse(stored["body"], status_code=stored["status_code"], headers={"Idempotent-Replayed": "true"})
    try:
        resource, started = await _create(documents, extractions, doc_type, data, file.filename, dedupe)
    except BaseException:
        await keys.release(key)
        raise
    response = _json(resource, started)
    await keys.complete(key, response.status_code, resource.model_dump(mode="json"))
    return response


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
