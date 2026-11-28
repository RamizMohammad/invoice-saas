"""
The extraction resource the /v1 API returns.

One resource per document, addressed by the document id:

    status    pending | queued | processing | completed | failed
    result    the latest successful extraction (fields with confidence, line
              items), present once there is one; it stays present while a
              re-extraction is queued
    error     why the last run failed, when status is failed
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from src.documents.models.document import DocumentStatus
from src.extraction.models.outcome import ExtractionStatus, FieldValue


class PublicStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


_STATUS = {
    DocumentStatus.UPLOADED: PublicStatus.PENDING,
    DocumentStatus.QUEUED: PublicStatus.QUEUED,
    DocumentStatus.PROCESSING: PublicStatus.PROCESSING,
    DocumentStatus.EXTRACTED: PublicStatus.COMPLETED,
    DocumentStatus.REVIEWED: PublicStatus.COMPLETED,
    DocumentStatus.FAILED: PublicStatus.FAILED,
}


def document_statuses(status: PublicStatus) -> list[DocumentStatus]:
    """The stored document statuses one public status stands for (completed is extracted or reviewed)."""
    return [stored for stored, public in _STATUS.items() if public is status]


class PublicFile(BaseModel):
    filename: str
    content_type: str
    size_bytes: int
    page_count: int


class PublicError(BaseModel):
    code: str
    message: str


class PublicWarning(BaseModel):
    code: str
    message: str


class PublicResult(BaseModel):
    extraction_id: str
    status: ExtractionStatus = Field(description="SUCCESS or PARTIAL_SUCCESS (warnings say what is missing)")
    engine: str | None
    model_version: str | None
    extracted_at: datetime
    reviewed: bool = Field(description="A person corrected or confirmed the fields")
    revision: int
    warnings: list[PublicWarning]
    fields: dict[str, FieldValue]
    line_items: list[dict[str, FieldValue]]


class PublicExtraction(BaseModel):
    id: str = Field(description="The document id; use it to poll GET /extractions/{id}")
    object: str = "extraction"
    doc_type: str
    status: PublicStatus
    file: PublicFile
    created_at: datetime
    updated_at: datetime
    result: PublicResult | None = None
    error: PublicError | None = None

    @classmethod
    def build(cls, document: dict[str, Any], record: dict[str, Any] | None) -> PublicExtraction:
        status = _STATUS[DocumentStatus(document["status"])]
        result = None
        if record is not None and record.get("status") != ExtractionStatus.ERROR:
            result = PublicResult(
                extraction_id=record["_id"],
                status=record["status"],
                engine=record.get("engine"),
                model_version=record.get("model_version"),
                extracted_at=record["finished_at"],
                reviewed=bool(record.get("corrections")) or document["status"] == DocumentStatus.REVIEWED,
                revision=record.get("revision") or 0,
                warnings=[PublicWarning(**w) for w in record.get("warnings") or []],
                fields=record.get("fields") or {},
                line_items=record.get("line_items") or [],
            )
        error = document.get("error") if status is PublicStatus.FAILED else None
        return cls(
            id=document["_id"],
            doc_type=document["doc_type"],
            status=status,
            file=PublicFile(
                filename=document["filename"],
                content_type=document["content_type"],
                size_bytes=document["size_bytes"],
                page_count=document["page_count"],
            ),
            created_at=document["created_at"],
            updated_at=document["updated_at"],
            result=result,
            error=PublicError(code=error["code"], message=error["message"]) if error else None,
        )
