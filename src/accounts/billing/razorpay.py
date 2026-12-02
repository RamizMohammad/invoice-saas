"""
The few Razorpay calls billing needs, and its two signatures.

    create_subscription   POST /subscriptions
    get_subscription      GET  /subscriptions/{id}
    cancel_subscription   POST /subscriptions/{id}/cancel

    checkout_signature_ok   Checkout's handler: HMAC-SHA256(key_secret, "<payment_id>|<subscription_id>")
    webhook_signature_ok    X-Razorpay-Signature: HMAC-SHA256(webhook_secret, raw body)
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

import httpx2

from src.accounts.settings import RazorpaySettings
from src.utils.errors import ServiceUnavailableError

logger = logging.getLogger(__name__)


def _hmac_ok(secret: str, message: bytes, signature: str) -> bool:
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, (signature or "").strip().lower())


def checkout_signature_ok(key_secret: str, *, payment_id: str, subscription_id: str, signature: str) -> bool:
    return _hmac_ok(key_secret, f"{payment_id}|{subscription_id}".encode(), signature)


def webhook_signature_ok(webhook_secret: str, body: bytes, signature: str) -> bool:
    return _hmac_ok(webhook_secret, body, signature)


class RazorpayClient:
    def __init__(self, settings: RazorpaySettings, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        secret = settings.key_secret.get_secret_value() if settings.key_secret else ""
        self._http = httpx2.AsyncClient(
            base_url=settings.api_url.rstrip("/"),
            auth=(settings.key_id, secret),
            timeout=settings.timeout_seconds,
            transport=transport,
        )

    async def _call(self, method: str, path: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            response = await self._http.request(method, path, json=json)
        except httpx2.HTTPError as exc:
            logger.warning("Razorpay unreachable | %s %s | %s", method, path, exc)
            raise ServiceUnavailableError("Payments are unavailable right now. Try again shortly.") from exc
        if response.status_code >= 400:
            try:
                description = response.json()["error"]["description"]
            except Exception:
                description = response.text[:200]
            logger.warning("Razorpay error | %s %s | %s %s", method, path, response.status_code, description)
            raise ServiceUnavailableError(f"Razorpay refused the request: {description}")
        return response.json()

    async def create_subscription(self, *, plan_id: str, notes: dict[str, str]) -> dict[str, Any]:
        return await self._call(
            "POST",
            "/subscriptions",
            {"plan_id": plan_id, "total_count": self._settings.total_count, "customer_notify": 1, "notes": notes},
        )

    async def get_subscription(self, subscription_id: str) -> dict[str, Any]:
        return await self._call("GET", f"/subscriptions/{subscription_id}")

    async def cancel_subscription(self, subscription_id: str, *, at_cycle_end: bool) -> dict[str, Any]:
        return await self._call(
            "POST", f"/subscriptions/{subscription_id}/cancel", {"cancel_at_cycle_end": 1 if at_cycle_end else 0}
        )

    async def close(self) -> None:
        await self._http.aclose()
