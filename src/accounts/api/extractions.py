"""
Extractions for one account, forwarded to the extraction service. The same
routes are served twice, with different callers:

    /api/...  the dashboard, signed in with a Bearer token
    /v1/...   the customer API, with `X-API-Key: ep_...`

    POST   /extractions              upload a file (+ doc_type, products) -> 202, or 200 for this account's copy
    GET    /extractions              this account's extractions, newest first
    GET    /extractions/{id}         status; the result once completed
    PATCH  /extractions/{id}/fields  correct fields
    GET    /extractions/{id}/export  ?format=json|csv|xlsx
    DELETE /extractions/{id}         owners, admins and API keys
    GET    /doc-types                the supported document types
    GET    /usage                    this month's documents against the plan's limit

Bodies are the extraction service's, plus `uploaded_by` (a user id) and
`api_key_id`. An upload past the plan's monthly limit answers 402.
"""

# No `from __future__ import annotations`: the routes below are defined inside build_router, and FastAPI
# must see CallerDep as a real object, not a string naming a local variable.

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse

from src.accounts.api.deps import ExtractionAccessDep, ResourcesDep, UsageServiceDep
from src.accounts.models.responses import UsageResponse
from src.accounts.services.member_service import Caller
from src.extraction.postprocess.products import parse_products
from src.utils.errors import PayloadTooLargeError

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


def build_router(get_caller: Callable[..., Awaitable[Caller]]) -> APIRouter:
    router = APIRouter()
    CallerDep = Annotated[Caller, Depends(get_caller)]

    @router.post(
        "/extractions",
        status_code=status.HTTP_202_ACCEPTED,
        summary="Upload a document and extract it",
        responses={402: {"description": "The plan's monthly document limit is reached"}},
    )
    async def upload(
        caller: CallerDep,
        service: ExtractionAccessDep,
        resources: ResourcesDep,
        file: Annotated[UploadFile, File()],
        doc_type: Annotated[str, Form()] = "invoice",
        products: Annotated[
            str | None,
            Form(description="Optional JSON array of PO/catalogue lines to match line items against"),
        ] = None,
    ) -> JSONResponse:
        if products:
            parse_products(products)  # 400 before the upload counts against the plan
        data = await _read_capped(file, resources.settings.extraction.max_upload_mb)
        body, status_code = await service.upload(
            caller,
            doc_type=doc_type,
            filename=file.filename,
            content_type=file.content_type or "application/octet-stream",
            data=data,
            products=products,
        )
        return JSONResponse(body, status_code=status_code)

    @router.get("/extractions", summary="This account's extractions, newest first")
    async def list_extractions(
        caller: CallerDep,
        service: ExtractionAccessDep,
        doc_type: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(description="next_cursor from the previous page")] = None,
    ) -> dict[str, Any]:
        return await service.list(caller, limit=limit, cursor=cursor, doc_type=doc_type)

    @router.get("/extractions/{extraction_id}", summary="Status and result")
    async def get_extraction(extraction_id: str, caller: CallerDep, service: ExtractionAccessDep) -> dict[str, Any]:
        return await service.get(caller, extraction_id)

    @router.patch("/extractions/{extraction_id}/fields", summary="Correct fields")
    async def correct_fields(
        extraction_id: str,
        caller: CallerDep,
        service: ExtractionAccessDep,
        body: Annotated[dict[str, Any], Body(description="Same body as the extraction service's PATCH .../fields")],
    ) -> dict[str, Any]:
        return await service.correct(caller, extraction_id, body)

    @router.get("/extractions/{extraction_id}/export", summary="Download the result", response_class=Response)
    async def export_extraction(
        extraction_id: str,
        caller: CallerDep,
        service: ExtractionAccessDep,
        export_format: Annotated[str, Query(alias="format")] = "json",
    ) -> Response:
        upstream = await service.export(caller, extraction_id, export_format)
        headers = {}
        if "content-disposition" in upstream.headers:
            headers["Content-Disposition"] = upstream.headers["content-disposition"]
        return Response(content=upstream.content, media_type=upstream.headers.get("content-type"), headers=headers)

    @router.delete("/extractions/{extraction_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete")
    async def delete_extraction(extraction_id: str, caller: CallerDep, service: ExtractionAccessDep) -> Response:
        await service.delete(caller, extraction_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get("/doc-types", summary="Supported document types")
    async def doc_types(caller: CallerDep, resources: ResourcesDep) -> dict[str, Any]:
        return await resources.extraction.doc_types()

    @router.get("/usage", response_model=UsageResponse, summary="This month's usage against the plan")
    async def usage(caller: CallerDep, service: UsageServiceDep) -> UsageResponse:
        return await service.current(caller)

    return router
