"""
Engine contract shared by every document type.

An engine reads one document and returns raw *blocks* (the JSON each model
call produced, keyed by block name) plus token usage and, if the engine
reports it, a confidence per output field. Everything after that (QR
corrections, GSTIN repair, date normalisation, signature checks, field
confidence) is the document type's pipeline, so it runs the same whichever
engine answered.

Blocks for an invoice: "invoice" (required), "fs", "items".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class EngineRequest:
    tenant_id: str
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
    # Output field path -> 0..1, when the engine reports it (the in-house model does, Gemini does not).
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

    @property
    def mean_confidence(self) -> float | None:
        if not self.confidence:
            return None
        return sum(self.confidence.values()) / len(self.confidence)


class ExtractionEngine(Protocol):
    name: str

    async def extract(self, request: EngineRequest) -> EngineOutput: ...


class EngineError(Exception):
    """An engine failure with a stable code, classified as-is by classify_exception."""

    def __init__(self, error_code: str, user_message: str, *, detail: str | None = None) -> None:
        super().__init__(detail or user_message)
        self.error_code = error_code
        self.user_message = user_message
