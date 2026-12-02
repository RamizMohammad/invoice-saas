"""
Extraction in the extraction container, called from the app's job worker.

The app container sets ENGINE__URL, and every extraction is sent to
POST {ENGINE__URL}/v1/extract (src/extraction/main.py), so this process never
loads OCR, Gemini or OpenCV. extract() always returns an outcome: when the
service can't be reached after ENGINE__CONNECT_RETRIES tries, or answers
with an error, the outcome is an ERROR the document is marked failed with.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

import httpx2

from src.common.config import EngineServiceSettings
from src.common.context import RequestContext
from src.extraction.models.outcome import (
    EngineAttempt,
    EngineRequest,
    ExtractionOutcome,
    ExtractionStatus,
    Usage,
    outcome_from_dict,
)

logger = logging.getLogger(__name__)


class RemoteExtractor:
    def __init__(self, settings: EngineServiceSettings, *, transport: httpx2.AsyncBaseTransport | None = None):
        if not settings.url:
            raise ValueError("RemoteExtractor needs ENGINE__URL")
        self._settings = settings
        self._url = settings.url.rstrip("/") + "/v1/extract"
        self._headers = {"X-Engine-Key": settings.key.get_secret_value()} if settings.key else {}
        self._transport = transport

    @property
    def engine_names(self) -> list[str]:
        return ["remote"]

    async def extract(self, request: EngineRequest) -> ExtractionOutcome:
        started = time.monotonic()
        headers = {**self._headers, "X-Request-ID": RequestContext.get_request_id() or ""}
        form = {
            "doc_type": request.doc_type,
            "page_count": str(request.page_count),
            "document_id": request.document_id,
            "options": json.dumps(request.options or {}),
        }
        delay = 1.0
        last_error = ""
        async with httpx2.AsyncClient(timeout=self._settings.timeout_seconds, transport=self._transport) as client:
            for attempt in range(1, self._settings.connect_retries + 2):
                try:
                    response = await client.post(
                        self._url,
                        files={"file": ("document", request.file_bytes, request.mime_type)},
                        data=form,
                        headers=headers,
                    )
                except (httpx2.ConnectError, httpx2.RemoteProtocolError) as exc:
                    last_error = f"{type(exc).__name__}: {exc}"
                    logger.warning("Extraction service unreachable (try %d) | %s", attempt, last_error)
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 15.0)
                    continue
                except httpx2.TimeoutException:
                    return _failed(request, started, "extraction_timeout", "Extraction took too long.", "timeout")
                if response.status_code == 200:
                    try:
                        return outcome_from_dict(response.json())
                    except (ValueError, KeyError, TypeError) as exc:
                        return _failed(
                            request,
                            started,
                            "extraction_bad_response",
                            "The extraction service answered badly.",
                            str(exc),
                        )
                if response.status_code in (502, 503, 504):
                    last_error = f"status={response.status_code}"
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 15.0)
                    continue
                return _failed(
                    request,
                    started,
                    "extraction_service_error",
                    "The extraction service returned an error.",
                    f"status={response.status_code} body={response.text[:300]}",
                )
        return _failed(
            request, started, "extraction_service_unavailable", "The extraction service is unavailable.", last_error
        )


def _failed(request: EngineRequest, started: float, code: str, message: str, detail: str) -> ExtractionOutcome:
    logger.error("Remote extraction failed | document=%s | code=%s | %s", request.document_id, code, detail)
    return ExtractionOutcome(
        status=ExtractionStatus.ERROR,
        message="Extraction failed",
        usage=Usage(pages=request.page_count),
        attempts=[EngineAttempt("remote", "error", int((time.monotonic() - started) * 1000), code, detail[:500])],
        error_code=code,
        error_message=message,
        error_detail=detail[:2000],
    )
