"""GET /api/doc-types: the document types this platform extracts, their routes, formats and fields."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from src.engine.extraction.registry import document_types
from src.platform.account.dependencies import CurrentUser

router = APIRouter()


class DocTypeInfo(BaseModel):
    name: str
    label: str
    description: str
    path: str
    mime_types: list[str]
    fields: list[str]
    line_items_key: str
    line_item_fields: list[str]


class DocTypeListResponse(BaseModel):
    items: list[DocTypeInfo]


@router.get("/doc-types", response_model=DocTypeListResponse, summary="Supported document types and their fields")
async def list_doc_types(principal: CurrentUser) -> DocTypeListResponse:
    return DocTypeListResponse(
        items=[
            DocTypeInfo(
                name=spec.name,
                label=spec.label,
                description=spec.description,
                path=f"/api/{spec.slug}",
                mime_types=list(spec.mime_types),
                fields=spec.result_schema.field_paths(),
                line_items_key=spec.result_schema.line_items_key,
                line_item_fields=spec.result_schema.line_item_fields(),
            )
            for spec in document_types()
        ]
    )
