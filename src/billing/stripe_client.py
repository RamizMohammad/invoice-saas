"""
A small Stripe client over its REST API (form-encoded POSTs), covering what
billing needs: customers, Checkout sessions, customer-portal sessions, and
webhook signature checks. No SDK: fewer moving parts, and tests swap the
transport for an httpx2.MockTransport.

Stripe signs webhooks as `Stripe-Signature: t=<ts>,v1=<HMAC-SHA256(secret, "<ts>.<body>")>`,
the same scheme our own outbound webhooks use, so one verifier serves both.
"""

from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import urlencode

import httpx2

from src.common.config.settings import BillingSettings
from src.common.errors.exceptions import AppError, BadRequestError, ServiceUnavailableError
from src.webhooks.signing import verify_signature

logger = logging.getLogger(__name__)

STRIPE_SIGNATURE_HEADER = "Stripe-Signature"


class StripeApiError(AppError):
    status_code, code, message = 502, "billing_provider_error", "The billing provider returned an error."


def _form(data: dict[str, Any], prefix: str = "") -> list[tuple[str, str]]:
    """Stripe's nested form encoding: metadata[tenant_id]=..., line_items[0][price]=..."""
    pairs: list[tuple[str, str]] = []
    for key, value in data.items():
        name = f"{prefix}[{key}]" if prefix else str(key)
        if isinstance(value, dict):
            pairs += _form(value, name)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                key = f"{name}[{index}]"
                pairs += _form(item, key) if isinstance(item, dict) else [(key, str(item))]
        elif isinstance(value, bool):
            pairs.append((name, "true" if value else "false"))
        elif value is not None:
            pairs.append((name, str(value)))
    return pairs


class StripeClient:
    def __init__(self, settings: BillingSettings, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._transport = transport

    def _require(self) -> str:
        if self._settings.stripe_secret_key is None:
            raise ServiceUnavailableError("Billing is not configured.")
        return self._settings.stripe_secret_key.get_secret_value()

    async def _post(self, path: str, data: dict[str, Any], *, idempotency_key: str | None = None) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._require()}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        try:
            async with httpx2.AsyncClient(
                base_url=self._settings.stripe_api_base, timeout=20.0, transport=self._transport
            ) as client:
                response = await client.post(path, content=urlencode(_form(data)), headers=headers)
        except httpx2.HTTPError as exc:
            logger.error("Stripe unreachable | path=%s | %s", path, type(exc).__name__)
            raise ServiceUnavailableError("The billing provider is unreachable. Try again shortly.") from exc
        body = response.json() if response.content else {}
        if response.status_code >= 400:
            error = body.get("error") or {}
            logger.error(
                "Stripe error | path=%s | http=%d | type=%s | code=%s",
                path,
                response.status_code,
                error.get("type"),
                error.get("code"),
            )
            raise StripeApiError()
        return body

    async def create_customer(self, *, tenant_id: str, name: str, email: str | None) -> str:
        body = await self._post(
            "/v1/customers",
            {"name": name, "email": email, "metadata": {"tenant_id": tenant_id}},
            idempotency_key=f"customer-{tenant_id}",
        )
        return body["id"]

    async def create_checkout_session(self, *, customer_id: str, price_id: str, tenant_id: str, plan: str) -> str:
        body = await self._post(
            "/v1/checkout/sessions",
            {
                "mode": "subscription",
                "customer": customer_id,
                "client_reference_id": tenant_id,
                "line_items": [{"price": price_id, "quantity": 1}],
                "success_url": self._settings.checkout_success_url,
                "cancel_url": self._settings.checkout_cancel_url,
                "allow_promotion_codes": True,
                "metadata": {"tenant_id": tenant_id, "plan": plan},
                "subscription_data": {"metadata": {"tenant_id": tenant_id, "plan": plan}},
            },
        )
        return body["url"]

    async def create_portal_session(self, *, customer_id: str) -> str:
        body = await self._post(
            "/v1/billing_portal/sessions", {"customer": customer_id, "return_url": self._settings.portal_return_url}
        )
        return body["url"]

    def parse_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]:
        secret = self._settings.stripe_webhook_secret
        if secret is None:
            raise ServiceUnavailableError("Billing webhooks are not configured.")
        if not signature or not verify_signature(secret.get_secret_value(), payload, signature):
            raise BadRequestError("Invalid Stripe signature.")
        try:
            event = json.loads(payload)
        except ValueError as exc:
            raise BadRequestError("Invalid JSON payload.") from exc
        if not isinstance(event, dict) or "id" not in event or "type" not in event:
            raise BadRequestError("Not a Stripe event.")
        return event
