"""GET /v1/doc-types: the document types this service extracts, their formats and fields."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from src.extraction.doc_types import document_types

router = APIRouter()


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
