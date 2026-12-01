"""
Client for our extraction model, served by services/lightocr.

The model gets a prompt and the file, and answers with the extracted JSON.
It does not know the document type: the prompt says what to read.

    POST {LIGHTOCR__URL}/api/v1/extract        multipart/form-data
        file     the document (PDF or image), with its content type
        prompt   the extraction prompt (src/extraction/prompts/)
        schema   the JSON schema the answer must follow (src/extraction/schemas/)

    200  the extracted JSON object, nothing around it
         X-Model-Version header, optional: stored on the extraction record

Anything else (no answer, a timeout, a non-200 status, a body that is not a
JSON object) raises EngineError, and the extractor falls back to Gemini.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx2

from src.common.config.settings import LightOcrSettings
from src.common.context.request_context import RequestContext
from src.extraction.models.outcome import EngineError


@dataclass(frozen=True)
class ModelCallResult:
    data: dict[str, Any]
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    raw_response: str = field(default="", repr=False)


class ModelClient:
    def __init__(self, settings: LightOcrSettings, *, transport: httpx2.BaseTransport | None = None) -> None:
        if not settings.url:
            raise ValueError("ModelClient needs LIGHTOCR__URL")
        self._url = settings.url.rstrip("/") + "/api/v1/extract"
        self._timeout = settings.timeout_seconds
        self._transport = transport
        self.model = "lightocr"

    def generate_json(
        self, *, file_bytes: bytes, mime_type: str, prompt: str, response_schema: dict, **_: Any
    ) -> ModelCallResult:
        """One prompt over one file. Runs synchronously; the extractor calls it in a thread."""
        try:
            with httpx2.Client(timeout=self._timeout, transport=self._transport) as client:
                response = client.post(
                    self._url,
                    files={"file": ("document", file_bytes, mime_type)},
                    data={"prompt": prompt, "schema": json.dumps(response_schema)},
                    headers={"X-Request-ID": RequestContext.get_request_id() or ""},
                )
        except httpx2.TimeoutException as exc:
            raise EngineError("model_timeout", "The extraction model did not answer in time.") from exc
        except httpx2.HTTPError as exc:
            raise EngineError("model_unavailable", "The extraction model is unreachable.", detail=str(exc)) from exc

        if response.status_code != 200:
            raise EngineError(
                "model_http_error",
                "The extraction model returned an error.",
                detail=f"status={response.status_code} body={response.text[:300]}",
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise EngineError("model_bad_response", "The extraction model returned invalid JSON.") from exc
        if not isinstance(data, dict):
            raise EngineError("model_bad_response", "The extraction model did not return a JSON object.")
        if version := response.headers.get("x-model-version"):
            self.model = version
        return ModelCallResult(data=data, raw_response=response.text)
