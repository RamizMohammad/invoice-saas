"""
The in-house OCR model, called over HTTP. One engine serves every document type.

Request (draft contract, to be confirmed against the real endpoint):

    POST {INHOUSE__URL}
    Authorization: Bearer {INHOUSE__API_KEY}        (when set)
    X-Request-ID:  <request id, for log correlation>
    {
      "doc_type":    "invoice",
      "mime_type":   "application/pdf",
      "page_count":  2,
      "file_base64": "<the original file>",
      "options":     {"excluded_pans": [...]}
    }

Response 200:

    {
      "model_version": "ocr-2026-11-01",
      "blocks": {                       # same keys as the Gemini schemas
        "invoice": {...},               # required
        "fs":      {...} | null,
        "items":   {...} | null
      },
      "errors":     {"items": "reason"},             # optional, per block
      "confidence": {"invoice.invoice_number": 0.97,  # optional, output field
                     "line_items.0.quantity": 0.91}  #   paths, 0..1
    }

Any other status, a body that does not match, or a missing "invoice" block
is an engine error, which sends the document to the next engine.
"""

from __future__ import annotations

import base64
import logging
from typing import Any

import httpx2
from pydantic import BaseModel, Field, ValidationError

from src.common.config.settings import InHouseEngineSettings
from src.common.context.request_context import RequestContext
from src.engine.extraction.engines.base import EngineCall, EngineError, EngineOutput, EngineRequest

logger = logging.getLogger(__name__)


class _InHouseResponse(BaseModel):
    model_version: str = "unknown"
    blocks: dict[str, dict[str, Any] | None]
    errors: dict[str, str] = Field(default_factory=dict)
    confidence: dict[str, float] = Field(default_factory=dict)


class InHouseEngine:
    name = "inhouse"

    def __init__(self, settings: InHouseEngineSettings, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        if not settings.url:
            raise ValueError("InHouseEngine needs INHOUSE__URL")
        self._settings = settings
        self._transport = transport

    async def extract(self, request: EngineRequest) -> EngineOutput:
        headers = {"X-Request-ID": RequestContext.get_request_id() or ""}
        if self._settings.api_key is not None:
            headers["Authorization"] = f"Bearer {self._settings.api_key.get_secret_value()}"
        payload = {
            "doc_type": request.doc_type,
            "mime_type": request.mime_type,
            "page_count": request.page_count,
            "file_base64": base64.b64encode(request.file_bytes).decode("ascii"),
            "options": request.options,
        }

        async with httpx2.AsyncClient(timeout=self._settings.timeout_seconds, transport=self._transport) as client:
            response = await client.post(self._settings.url or "", json=payload, headers=headers)

        if response.status_code != 200:
            raise EngineError(
                "inhouse_http_error",
                "The in-house model returned an error.",
                detail=f"status={response.status_code} body={response.text[:300]}",
            )
        try:
            body = _InHouseResponse.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise EngineError(
                "inhouse_bad_response", "The in-house model returned an unreadable response.", detail=str(exc)[:300]
            ) from exc
        # Each document type's main block is named after the type ("invoice").
        if not body.blocks.get(request.doc_type):
            raise EngineError("inhouse_empty_result", "The in-house model returned no data.")

        logger.info("In-house extraction done | model=%s | fields_scored=%d", body.model_version, len(body.confidence))
        return EngineOutput(
            engine=self.name,
            model_version=body.model_version,
            blocks=body.blocks,
            errors=body.errors,
            calls=[EngineCall(name="inhouse_extraction")],
            confidence={path: max(0.0, min(1.0, value)) for path, value in body.confidence.items()},
        )
