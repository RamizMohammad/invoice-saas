"""
HTTP client for the extraction service's /v1 API.

The accounts app is the only caller that holds the extraction service's key.
Its errors are passed through with their status and code (a 404 stays a
404). A 5xx, a timeout, a refused connection or a rejected key means the
extraction service is unavailable to us, so the caller gets 503.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx2

from src.app.accounts.settings import ExtractionServiceSettings
from src.common.errors import AppError, ServiceUnavailableError

logger = logging.getLogger(__name__)

_UNAVAILABLE = "The extraction service is unavailable. Try again shortly."


class ExtractionServiceError(AppError):
    """A 4xx answer from the extraction service, passed on as it is."""

    def __init__(self, status_code: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(message, details=details)
        self.status_code = status_code
        self.code = code


class ExtractionClient:
    def __init__(self, settings: ExtractionServiceSettings, *, transport: httpx2.AsyncBaseTransport | None = None):
        headers = {"X-API-Key": settings.api_key.get_secret_value()} if settings.api_key else {}
        self._http = httpx2.AsyncClient(
            base_url=settings.url.rstrip("/"), headers=headers, timeout=settings.timeout_seconds, transport=transport
        )

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx2.Response:
        try:
            response = await self._http.request(method, path, **kwargs)
        except httpx2.HTTPError as exc:
            logger.error("Extraction service unreachable | %s %s | %s", method, path, type(exc).__name__)
            raise ServiceUnavailableError(_UNAVAILABLE) from exc
        if response.status_code >= 500 or response.status_code in (401, 403):
            # 401/403: our key is wrong, which the end user cannot fix.
            error = _error_of(response)
            logger.error(
                "Documents API error | %s %s | status=%d code=%s", method, path, response.status_code, error.get("code")
            )
            if error.get("code") == "storage_unavailable":
                # File storage is down, not extraction; say so.
                raise ServiceUnavailableError(error.get("message") or _UNAVAILABLE)
            raise ServiceUnavailableError(_UNAVAILABLE)
        if response.status_code >= 400:
            error = _error_of(response)
            raise ExtractionServiceError(
                response.status_code, error.get("code", "bad_request"), error.get("message", ""), error.get("details")
            )
        return response

    async def create(
        self, *, doc_type: str, filename: str, content_type: str, data: bytes, products: str | None = None
    ) -> tuple[dict[str, Any], int]:
        """Always a new extraction (dedupe=false): ownership and duplicates are handled per account here."""
        response = await self._request(
            "POST",
            "/v1/extractions",
            files={"file": (filename, data, content_type)},
            data={"doc_type": doc_type, "dedupe": "false", **({"products": products} if products else {})},
        )
        return response.json(), response.status_code

    async def get(self, extraction_id: str) -> dict[str, Any]:
        return (await self._request("GET", f"/v1/extractions/{extraction_id}")).json()

    async def get_many(self, extraction_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not extraction_ids:
            return {}
        params = {"ids": ",".join(extraction_ids), "limit": len(extraction_ids)}
        items = (await self._request("GET", "/v1/extractions", params=params)).json()["items"]
        return {item["id"]: item for item in items}

    async def correct(self, extraction_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return (await self._request("PATCH", f"/v1/extractions/{extraction_id}/fields", json=body)).json()

    async def review(self, extraction_id: str) -> dict[str, Any]:
        return (await self._request("POST", f"/v1/extractions/{extraction_id}/review")).json()

    async def file(self, extraction_id: str) -> httpx2.Response:
        return await self._request("GET", f"/v1/extractions/{extraction_id}/file")

    async def export(self, extraction_id: str, export_format: str) -> httpx2.Response:
        return await self._request("GET", f"/v1/extractions/{extraction_id}/export", params={"format": export_format})

    async def delete(self, extraction_id: str) -> None:
        try:
            await self._request("DELETE", f"/v1/extractions/{extraction_id}")
        except ExtractionServiceError as exc:
            if exc.status_code != 404:  # already gone is fine
                raise

    async def doc_types(self) -> dict[str, Any]:
        return (await self._request("GET", "/v1/doc-types")).json()

    async def ping(self) -> None:
        response = await self._http.get("/health")
        if response.status_code != 200:
            try:
                checks = response.json().get("checks") or {}
                down = [name for name, check in checks.items() if check.get("status") != "ok"]
            except (ValueError, AttributeError):
                down = []
            # e.g. "documents API down: storage" when PixelVault is unreachable.
            raise ConnectionError(f"documents API down: {', '.join(down) or response.status_code}")

    async def close(self) -> None:
        await self._http.aclose()


def _error_of(response: httpx2.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    error = body.get("error") if isinstance(body, dict) else None
    return error if isinstance(error, dict) else {}
