from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from src.documents.models.document import DocumentStatus
from src.extraction.models.outcome import ExtractionStatus, FieldValue


class ExtractRequest(BaseModel):
    template_id: str | None = Field(default=None, description="Template to apply; the tenant default when omitted")


class ExtractAcceptedResponse(BaseModel):
    document_id: str
    status: DocumentStatus
    job_id: str
    already_queued: bool = False
    """True when an extraction was already queued or running; no new job was started."""


class WarningInfo(BaseModel):
    code: str
    message: str


class EngineAttemptInfo(BaseModel):
    engine: str
    outcome: str
    duration_ms: int
    error_code: str | None = None
    mean_confidence: float | None = None


class CorrectionInfo(BaseModel):
    at: datetime
    by: str | None
    changes: list[dict[str, Any]]


class ExtractionFieldsResponse(BaseModel):
    document_id: str
    extraction_id: str
    doc_type: str
    status: ExtractionStatus
    message: str
    warnings: list[WarningInfo]
    engine: str | None
    model_version: str | None
    engine_attempts: list[EngineAttemptInfo]
    extracted_at: datetime
    fields: dict[str, FieldValue]
    line_items: list[dict[str, FieldValue]]
    result: dict[str, Any] = Field(description="The same values as `fields`, nested")
    revision: int = Field(description="Send back with PATCH to detect concurrent edits")
    corrections: list[CorrectionInfo] = Field(description="Audit trail of corrections, oldest first")

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> ExtractionFieldsResponse:
        return cls(
            document_id=record["document_id"],
            extraction_id=record["_id"],
            doc_type=record["doc_type"],
            status=record["status"],
            message=record["message"],
            warnings=[WarningInfo(**w) for w in record.get("warnings") or []],
            engine=record.get("engine"),
            model_version=record.get("model_version"),
            engine_attempts=[
                EngineAttemptInfo(**{k: a.get(k) for k in EngineAttemptInfo.model_fields})
                for a in record.get("engine_attempts") or []
            ],
            extracted_at=record["finished_at"],
            fields=record.get("fields") or {},
            line_items=record.get("line_items") or [],
            result=record.get("result") or {},
            revision=record.get("revision") or 0,
            corrections=[CorrectionInfo(**c) for c in record.get("corrections") or []],
        )
