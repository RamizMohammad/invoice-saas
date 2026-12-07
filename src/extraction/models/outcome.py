"""
The data passed through an extraction.

EngineRequest   the document handed to the extractor
EngineOutput    what one engine (our model or Gemini) returned: the JSON of
                each prompt, keyed by block ("invoice", "fs", "items")
EngineAttempt   one try of one engine, stored on the extraction record
ExtractionOutcome  the post-processed result handed back to the service

Status keeps the base semantics:
  SUCCESS          everything extracted
  PARTIAL_SUCCESS  the main block extracted, a secondary block failed (warnings say which)
  ERROR            nothing usable; error_code / error_message say why
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel


@dataclass(frozen=True)
class EngineRequest:
    document_id: str
    doc_type: str
    file_bytes: bytes = field(repr=False)
    mime_type: str
    page_count: int
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EngineCall:
    name: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0


@dataclass
class EngineOutput:
    engine: str
    model_version: str
    blocks: dict[str, dict[str, Any] | None]
    # Soft failures per block: the block is None and the reason is here.
    errors: dict[str, str] = field(default_factory=dict)
    calls: list[EngineCall] = field(default_factory=list)
    # Output field path -> 0..1, when the engine reports it.
    confidence: dict[str, float] = field(default_factory=dict)
    cost_usd: float = 0.0

    @property
    def input_tokens(self) -> int:
        return sum(call.input_tokens for call in self.calls)

    @property
    def output_tokens(self) -> int:
        return sum(call.output_tokens for call in self.calls)

    @property
    def cached_tokens(self) -> int:
        return sum(call.cached_tokens for call in self.calls)


@dataclass
class EngineAttempt:
    engine: str
    outcome: str  # ok | error | timeout
    duration_ms: int
    error_code: str | None = None
    detail: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class EngineError(Exception):
    """An engine failure with a stable code, classified as-is by classify_exception."""

    def __init__(self, error_code: str, user_message: str, *, detail: str | None = None) -> None:
        super().__init__(detail or user_message)
        self.error_code = error_code
        self.user_message = user_message


class IncompleteRead(EngineError):
    """
    An engine read the document but missed required fields. `partial` is what it did read;
    the extractor returns it as PARTIAL_SUCCESS when no later engine reads everything.
    """

    def __init__(self, error_code: str, user_message: str, *, partial: EngineOutput, missing: list[str]) -> None:
        super().__init__(error_code, user_message, detail="missing=" + ",".join(missing))
        self.partial = partial
        self.missing = missing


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
    # The master format (src/extraction/master/model.py) every output format is mapped from.
    master: dict[str, Any] | None = None


# --------------------------------------------------------------------------
# Wire format between the app and the extraction container
# --------------------------------------------------------------------------


def outcome_to_dict(outcome: ExtractionOutcome) -> dict[str, Any]:
    """ExtractionOutcome as JSON, sent by the extraction container (POST /v1/extract)."""
    return {
        "status": outcome.status.value,
        "message": outcome.message,
        "usage": asdict(outcome.usage),
        "engine": outcome.engine,
        "model_version": outcome.model_version,
        "attempts": [attempt.to_dict() for attempt in outcome.attempts],
        "result": outcome.result,
        "fields": {path: value.model_dump(mode="json") for path, value in outcome.fields.items()},
        "line_items": [
            {key: value.model_dump(mode="json") for key, value in row.items()} for row in outcome.line_items
        ],
        "warnings": [warning.to_dict() for warning in outcome.warnings],
        "error_code": outcome.error_code,
        "error_message": outcome.error_message,
        "error_detail": outcome.error_detail,
        "master": outcome.master,
    }


def outcome_from_dict(data: dict[str, Any]) -> ExtractionOutcome:
    """The inverse of outcome_to_dict, used by the app's RemoteExtractor."""
    return ExtractionOutcome(
        status=ExtractionStatus(data["status"]),
        message=data.get("message") or "",
        usage=Usage(**data.get("usage") or {"pages": 0}),
        engine=data.get("engine"),
        model_version=data.get("model_version"),
        attempts=[EngineAttempt(**attempt) for attempt in data.get("attempts") or []],
        result=data.get("result"),
        fields={path: FieldValue.model_validate(value) for path, value in (data.get("fields") or {}).items()},
        line_items=[
            {key: FieldValue.model_validate(value) for key, value in row.items()}
            for row in data.get("line_items") or []
        ],
        warnings=[Warning(**warning) for warning in data.get("warnings") or []],
        error_code=data.get("error_code"),
        error_message=data.get("error_message"),
        error_detail=data.get("error_detail"),
        master=data.get("master"),
    )
