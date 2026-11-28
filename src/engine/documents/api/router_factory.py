"""
Builds the intake routes for one document type.

    POST   /upload       multipart `file`
    GET    /             list, newest first, cursor paginated
    GET    /{id}         detail and status
    DELETE /{id}         delete the document and its files

Every registered document type gets these from the same code, under its
slug (/api/invoices, /api/bankdoc, ...); the extraction module adds
extract, fields and export (src/engine/extraction/api/routes.py).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status

from src.engine.documents.models.document import DocumentSource, DocumentStatus
from src.engine.documents.models.response_models import DocumentListResponse, DocumentResponse, UploadResponse
from src.engine.documents.repositories.document_repository import DocumentRepository
from src.engine.documents.services.document_service import DeleteHook, DocumentService
from src.platform.account.dependencies import CurrentUser, ResourcesDep

# Registered by modules that own data hanging off a document (extractions, ...).
DELETE_HOOK_FACTORIES: list = []


def get_document_service(resources: ResourcesDep) -> DocumentService:
    database = resources.mongo.database
    return DocumentService(
        repository=DocumentRepository(database),
        storage=resources.storage,
        upload_settings=resources.settings.upload,
        delete_hooks=[factory(resources) for factory in DELETE_HOOK_FACTORIES],
    )


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]


def register_delete_hook(factory) -> None:  # type: ignore[no-untyped-def]
    """`factory(resources) -> DeleteHook`, called per request."""
    DELETE_HOOK_FACTORIES.append(factory)


def build_document_router(doc_type: str, label: str, formats: str = "PDF or image") -> APIRouter:
    router = APIRouter()
    label = label.lower()

    @router.post(
        "/upload",
        response_model=UploadResponse,
        status_code=status.HTTP_201_CREATED,
        summary=f"Upload a {label} ({formats})",
        description=f"Accepted formats: {formats}. The type is detected from the file's content.",
        responses={200: {"model": UploadResponse, "description": "Identical file already uploaded"}},
    )
    async def upload(
        principal: CurrentUser,
        service: DocumentServiceDep,
        response: Response,
        file: Annotated[UploadFile, File(description="The document file")],
    ) -> UploadResponse:
        record, duplicate = await service.upload(principal, doc_type, file, source=DocumentSource.DASHBOARD)
        if duplicate:
            response.status_code = status.HTTP_200_OK
        return UploadResponse(**DocumentResponse.from_record(record).model_dump(), is_duplicate=duplicate)

    @router.get("", response_model=DocumentListResponse, summary=f"List {label} history")
    async def list_documents(
        principal: CurrentUser,
        service: DocumentServiceDep,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(description="next_cursor from the previous page")] = None,
        status_filter: Annotated[DocumentStatus | None, Query(alias="status")] = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> DocumentListResponse:
        records, next_cursor = await service.list(
            principal,
            doc_type,
            limit=limit,
            cursor=cursor,
            status=status_filter,
            created_from=created_from,
            created_to=created_to,
        )
        return DocumentListResponse(items=[DocumentResponse.from_record(r) for r in records], next_cursor=next_cursor)

    @router.get("/{document_id}", response_model=DocumentResponse, summary=f"{label.capitalize()} details and status")
    async def get_document(document_id: str, principal: CurrentUser, service: DocumentServiceDep) -> DocumentResponse:
        return DocumentResponse.from_record(await service.get(principal, doc_type, document_id))

    @router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, summary=f"Delete a {label}")
    async def delete_document(document_id: str, principal: CurrentUser, service: DocumentServiceDep) -> Response:
        await service.delete(principal, doc_type, document_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router


__all__ = ["DeleteHook", "build_document_router", "register_delete_hook"]
