"""
What a document type's extractor hands back to the extraction service.

Status keeps the base semantics:
  SUCCESS          everything extracted
  PARTIAL_SUCCESS  the main block extracted, a secondary block failed (warnings say which)
  ERROR            nothing usable; error_code / error_message say why
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from src.engine.extraction.engines.router import EngineAttempt


class ExtractionStatus(StrEnum):
    SUCCESS = "SUCCESS"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    ERROR = "ERROR"


class FieldSource(StrEnum):
    MODEL = "model"  # as the engine read it
    QR = "qr"  # taken from the signed e-invoice QR
    CHECKSUM = "checksum"  # GSTIN check character repaired
    DERIVED = "derived"  # computed locally (e.g. the PDF signature check)
    USER = "user"  # corrected by a person (phase 4)


class OriginalValue(BaseModel):
    """What the engine returned, kept when a person corrects the field."""

    value: Any = None
    confidence: float = 0.0
    source: FieldSource = FieldSource.MODEL


class FieldValue(BaseModel):
    value: Any = None
    confidence: float = 0.0
    source: FieldSource = FieldSource.MODEL
    original: OriginalValue | None = None


@dataclass
class Warning:
    code: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


@dataclass
class Usage:
    pages: int
    engine: str | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0


@dataclass
class ExtractionOutcome:
    status: ExtractionStatus
    message: str
    usage: Usage
    engine: str | None = None
    model_version: str | None = None
    attempts: list[EngineAttempt] = field(default_factory=list)
    result: dict[str, Any] | None = None
    fields: dict[str, FieldValue] = field(default_factory=dict)
    line_items: list[dict[str, FieldValue]] = field(default_factory=list)
    warnings: list[Warning] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    # Internal only: stored on the extraction record, never returned by the API.
    error_detail: str | None = None
