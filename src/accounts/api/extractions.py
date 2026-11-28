"""
Extractions for the signed-in user's account, forwarded to the extraction service:

    POST   /api/extractions              upload a file (+ doc_type) -> 202, or 200 for this account's copy
    GET    /api/extractions              this account's extractions, newest first
    GET    /api/extractions/{id}         status; the result once completed
    PATCH  /api/extractions/{id}/fields  correct fields
    GET    /api/extractions/{id}/export  ?format=json|csv|xlsx
    DELETE /api/extractions/{id}         owners and admins
    GET    /api/doc-types                the supported document types

Bodies are the extraction service's, plus `uploaded_by` (a user id).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, File, Form, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse

from src.accounts.api.deps import CurrentCaller, ExtractionAccessDep, ResourcesDep
from src.common.errors.exceptions import PayloadTooLargeError

router = APIRouter()

_CHUNK = 1024 * 1024


async def _read_capped(file: UploadFile, max_mb: int) -> bytes:
    limit = max_mb * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_CHUNK):
        total += len(chunk)
        if total > limit:
            raise PayloadTooLargeError(f"File is larger than {max_mb} MB.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/extractions", status_code=status.HTTP_202_ACCEPTED, summary="Upload a document and extract it")
async def upload(
    caller: CurrentCaller,
    service: ExtractionAccessDep,
    resources: ResourcesDep,
    file: Annotated[UploadFile, File()],
    doc_type: Annotated[str, Form()] = "invoice",
) -> JSONResponse:
    data = await _read_capped(file, resources.settings.extraction.max_upload_mb)
    body, status_code = await service.upload(
        caller,
        doc_type=doc_type,
        filename=file.filename,
        content_type=file.content_type or "application/octet-stream",
        data=data,
    )
    return JSONResponse(body, status_code=status_code)


@router.get("/extractions", summary="This account's extractions, newest first")
async def list_extractions(
    caller: CurrentCaller,
    service: ExtractionAccessDep,
    doc_type: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(description="next_cursor from the previous page")] = None,
) -> dict[str, Any]:
    return await service.list(caller, limit=limit, cursor=cursor, doc_type=doc_type)


@router.get("/extractions/{extraction_id}", summary="Status and result")
async def get_extraction(extraction_id: str, caller: CurrentCaller, service: ExtractionAccessDep) -> dict[str, Any]:
    return await service.get(caller, extraction_id)


@router.patch("/extractions/{extraction_id}/fields", summary="Correct fields")
async def correct_fields(
    extraction_id: str,
    caller: CurrentCaller,
    service: ExtractionAccessDep,
    body: Annotated[dict[str, Any], Body(description="Same body as the extraction service's PATCH .../fields")],
) -> dict[str, Any]:
    return await service.correct(caller, extraction_id, body)


@router.get("/extractions/{extraction_id}/export", summary="Download the result", response_class=Response)
async def export_extraction(
    extraction_id: str,
    caller: CurrentCaller,
    service: ExtractionAccessDep,
    export_format: Annotated[str, Query(alias="format")] = "json",
) -> Response:
    upstream = await service.export(caller, extraction_id, export_format)
    headers = {}
    if "content-disposition" in upstream.headers:
        headers["Content-Disposition"] = upstream.headers["content-disposition"]
    return Response(content=upstream.content, media_type=upstream.headers.get("content-type"), headers=headers)


@router.delete("/extractions/{extraction_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete")
async def delete_extraction(extraction_id: str, caller: CurrentCaller, service: ExtractionAccessDep) -> Response:
    await service.delete(caller, extraction_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/doc-types", summary="Supported document types")
async def doc_types(caller: CurrentCaller, resources: ResourcesDep) -> dict[str, Any]:
    return await resources.extraction.doc_types()
