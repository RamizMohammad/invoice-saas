from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from src.common.db.repository import Document
from src.documents.models.document import DocumentSource, DocumentStatus


class DocumentError(BaseModel):
    code: str
    message: str


class DocumentResponse(BaseModel):
    id: str
    doc_type: str
    filename: str
    content_type: str
    size_bytes: int
    page_count: int
    status: DocumentStatus
    source: DocumentSource
    template_id: str | None = None
    latest_extraction_id: str | None = None
    error: DocumentError | None = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, record: Document) -> DocumentResponse:
        return cls(
            id=record["_id"],
            doc_type=record["doc_type"],
            filename=record["filename"],
            content_type=record["content_type"],
            size_bytes=record["size_bytes"],
            page_count=record["page_count"],
            status=record["status"],
            source=record["source"],
            template_id=record.get("template_id"),
            latest_extraction_id=record.get("latest_extraction_id"),
            error=DocumentError(**record["error"]) if record.get("error") else None,
            created_at=record["created_at"],
            updated_at=record["updated_at"],
        )


class UploadResponse(DocumentResponse):
    is_duplicate: bool = False
    """True when this exact file was already uploaded; the existing document is returned."""


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    next_cursor: str | None
