"""
The few Razorpay calls billing needs, and its two signatures.

    create_subscription   POST /subscriptions
    get_subscription      GET  /subscriptions/{id}
    cancel_subscription   POST /subscriptions/{id}/cancel

    checkout_signature_ok   Checkout's handler: HMAC-SHA256(key_secret, "<payment_id>|<subscription_id>")
    webhook_signature_ok    X-Razorpay-Signature: HMAC-SHA256(webhook_secret, raw body)

Plans paid through Razorpay subscriptions.

    upgrade   owner/admin picks a plan: a Razorpay subscription is created and its id
              goes to Razorpay Checkout in the browser
    verify    Checkout's handler posts the payment id and signature back; once the
              signature checks out the account moves to the plan
    webhook   Razorpay reports every later change: renewals (charged), failed retries
              (halted), cancellations. The account follows.
    cancel    stops renewal at the end of the paid period; the cancelled event then
              moves the account back to the default plan

Which account a subscription belongs to comes from its notes, set here when it is
created. An account has one current subscription; a new one replaces the old once
it is paid, and the old one is cancelled at once. Events for a subscription that is
no longer the account's current one are ignored.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime
from typing import Any

import httpx2

from src.app.accounts.members import Caller, require_role
from src.app.accounts.models import BillingInfo, BillingPlan, SubscriptionCheckout
from src.app.accounts.roles import Role
from src.app.accounts.settings import PlanSettings, RazorpaySettings
from src.app.accounts.tables import AccountRepository, BillingEventRepository
from src.app.core.db import Document
from src.common.errors import BadRequestError, ConflictError, ServiceUnavailableError, UnauthorizedError

# ---- razorpay ------------------------------------------------------------------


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


# ---- billing -------------------------------------------------------------------


logger = logging.getLogger(__name__)

PAID = {"active", "authenticated"}
ACTIVE_EVENTS = {"subscription.authenticated", "subscription.activated", "subscription.charged", "subscription.resumed"}
ENDED_EVENTS = {
    "subscription.halted",
    "subscription.cancelled",
    "subscription.completed",
    "subscription.expired",
    "subscription.paused",
}


def _ts(value: Any) -> datetime | None:
    return datetime.fromtimestamp(int(value), UTC) if value else None


class BillingService:
    def __init__(
        self,
        *,
        settings: RazorpaySettings,
        plans: PlanSettings,
        accounts: AccountRepository,
        events: BillingEventRepository,
        client: RazorpayClient,
    ) -> None:
        self._settings = settings
        self._plans = plans
        self._accounts = accounts
        self._events = events
        self._client = client

    def _require_enabled(self) -> None:
        if not self._settings.enabled:
            raise ServiceUnavailableError("Payments are not set up on this server.")

    def info(self, caller: Caller) -> BillingInfo:
        account = caller.account
        return BillingInfo(
            enabled=self._settings.enabled,
            key_id=self._settings.key_id or None,
            plan=account["plan"],
            subscription_status=account.get("subscription_status"),
            subscription_plan=account.get("subscription_plan"),
            renews_at=account.get("subscription_current_end"),
            plans=[
                BillingPlan(name=name, monthly_documents=limit, purchasable=name in self._settings.plan_ids)
                for name, limit in self._plans.monthly_documents.items()
            ],
        )

    async def upgrade(self, caller: Caller, plan: str) -> SubscriptionCheckout:
        require_role(caller, Role.OWNER, Role.ADMIN)
        self._require_enabled()
        plan_id = self._settings.plan_ids.get(plan)
        if plan_id is None:
            raise BadRequestError(f"'{plan}' cannot be bought. Plans: {', '.join(self._settings.plan_ids) or 'none'}.")
        account = caller.account
        if account["plan"] == plan and account.get("subscription_status") in PAID:
            raise ConflictError(f"This account is already on {plan}.")
        subscription = await self._client.create_subscription(
            plan_id=plan_id, notes={"account_id": account["id"], "plan": plan}
        )
        logger.info("Subscription created | account=%s plan=%s sub=%s", account["id"], plan, subscription["id"])
        return SubscriptionCheckout(
            subscription_id=subscription["id"],
            key_id=self._settings.key_id,
            plan=plan,
            short_url=subscription.get("short_url"),
        )

    async def verify(self, caller: Caller, *, payment_id: str, subscription_id: str, signature: str) -> BillingInfo:
        require_role(caller, Role.OWNER, Role.ADMIN)
        self._require_enabled()
        secret = self._settings.key_secret.get_secret_value()  # type: ignore[union-attr]
        if not checkout_signature_ok(
            secret, payment_id=payment_id, subscription_id=subscription_id, signature=signature
        ):
            raise BadRequestError("The payment signature does not match.")
        subscription = await self._client.get_subscription(subscription_id)
        if (subscription.get("notes") or {}).get("account_id") != caller.account_id:
            raise BadRequestError("This subscription belongs to another account.")
        account = await self._apply(caller.account, subscription, event="checkout")
        caller.account.update(account or {})
        return self.info(caller)

    async def cancel(self, caller: Caller) -> BillingInfo:
        require_role(caller, Role.OWNER, Role.ADMIN)
        self._require_enabled()
        subscription_id = caller.account.get("subscription_id")
        if not subscription_id or caller.account.get("subscription_status") not in PAID:
            raise ConflictError("This account has no active subscription.")
        await self._client.cancel_subscription(subscription_id, at_cycle_end=True)
        account = await self._accounts.update_billing(caller.account_id, subscription_status="cancelling")
        caller.account.update(account or {})
        logger.info("Subscription set to end | account=%s sub=%s", caller.account_id, subscription_id)
        return self.info(caller)

    async def webhook(self, body: bytes, *, signature: str, event_id: str | None) -> str:
        """Applies one webhook delivery; returns what was done, for the log."""
        secret = self._settings.webhook_secret.get_secret_value() if self._settings.webhook_secret else ""
        if not secret or not webhook_signature_ok(secret, body, signature):
            raise UnauthorizedError("Invalid webhook signature.")
        try:
            payload = json.loads(body)
            event = payload["event"]
        except (ValueError, KeyError, TypeError) as exc:
            raise BadRequestError("Not a Razorpay event.") from exc
        if not event.startswith("subscription."):
            return "ignored"
        subscription = ((payload.get("payload") or {}).get("subscription") or {}).get("entity") or {}
        subscription_id = subscription.get("id")
        if not subscription_id:
            return "ignored"
        claim_id = event_id or f"{event}:{subscription_id}:{payload.get('created_at')}"
        if not await self._events.claim(claim_id, event=event, subscription_id=subscription_id):
            return "duplicate"
        account_id = (subscription.get("notes") or {}).get("account_id")
        account = await self._accounts.get_by_subscription(subscription_id)
        if account is None and account_id and event in ACTIVE_EVENTS:
            account = await self._accounts.get(account_id)
        if account is None:
            logger.warning("Webhook for an unknown subscription | event=%s sub=%s", event, subscription_id)
            return "unknown subscription"
        await self._apply(account, subscription, event=event)
        return "applied"

    async def _apply(self, account: Document, subscription: dict[str, Any], *, event: str) -> Document | None:
        subscription_id = subscription["id"]
        status = subscription.get("status") or ""
        current = account.get("subscription_id")
        plan = self._settings.plan_for(subscription.get("plan_id", "")) or (subscription.get("notes") or {}).get("plan")

        if subscription_id != current:
            if event not in ACTIVE_EVENTS and event != "checkout":
                logger.info("Event for a replaced subscription ignored | event=%s sub=%s", event, subscription_id)
                return account
            if status not in PAID:
                return account
            if current and account.get("subscription_status") in PAID | {"cancelling", "pending"}:
                # The account bought another plan; stop charging for the old one.
                try:
                    await self._client.cancel_subscription(current, at_cycle_end=False)
                except ServiceUnavailableError:
                    logger.exception("Could not cancel replaced subscription %s", current)

        values: dict[str, Any] = {
            "subscription_id": subscription_id,
            "subscription_plan": plan,
            "subscription_status": status or None,
            "subscription_current_end": _ts(subscription.get("current_end")),
        }
        if event in ENDED_EVENTS or status in {"halted", "cancelled", "completed", "expired", "paused"}:
            values["plan"] = self._plans.default
        elif (event in ACTIVE_EVENTS or event == "checkout") and status in PAID and plan:
            values["plan"] = plan
        if account.get("subscription_status") == "cancelling" and status == "active" and event != "checkout":
            values["subscription_status"] = "cancelling"
        updated = await self._accounts.update_billing(account["id"], **values)
        logger.info(
            "Billing updated | account=%s event=%s sub=%s status=%s plan=%s",
            account["id"],
            event,
            subscription_id,
            status,
            values.get("plan", account["plan"]),
        )
        return updated
