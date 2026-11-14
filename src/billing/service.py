"""
Billing: plans, Stripe Checkout and portal, subscription state from Stripe
webhooks, and the usage quota.

Source of truth
    Stripe owns the subscription. Its webhooks set the tenant's `plan` and
    `billing.*` (customer, subscription id and status, period, price). Events
    are processed once (stripe_events) and older events never overwrite
    newer state (billing.last_event_at).

Quota
    requests used in the period (billable usage events, one per extraction
    run that produced data) + extractions queued or running now + this one
    must stay within the plan's monthly_requests. Pages are counted too, for
    reporting, but do not bill. Checked when an extraction is requested; a run that is
    already queued is never stopped. The period is the Stripe subscription
    period when there is one, else the calendar month (UTC).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from pymongo import ASCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from src.account.repositories.tenant_repository import TenantRepository
from src.account.repositories.user_repository import UserRepository
from src.billing.models import PlanOption, UsageDay, UsageTotals
from src.billing.stripe_client import StripeClient
from src.common.auth.principal import Principal
from src.common.config.settings import BillingSettings
from src.common.db.repository import Document, utcnow
from src.common.errors.exceptions import AppError, BadRequestError, ConflictError, NotFoundError
from src.common.observability import metrics
from src.documents.models.document import DocumentStatus
from src.documents.repositories.document_repository import DocumentRepository
from src.extraction.repositories.extraction_repository import UsageRepository

logger = logging.getLogger(__name__)

BILLING_INDEXES: dict[str, list[IndexModel]] = {
    # Processed Stripe event ids, kept 30 days (Stripe retries for 3).
    "stripe_events": [IndexModel([("received_at", ASCENDING)], expireAfterSeconds=30 * 86400, name="received_ttl")],
}

ACTIVE_STATUSES = {"active", "trialing", "past_due"}
ENDED_STATUSES = {"canceled", "unpaid", "incomplete_expired"}


class QuotaExceededError(AppError):
    status_code, code = 402, "quota_exceeded"
    message = "Your plan's monthly extraction requests are used up. Upgrade your plan to continue."


def month_period(now: datetime) -> tuple[datetime, datetime]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=32)).replace(day=1)
    return start, end


def _ts(value: Any) -> datetime | None:
    return datetime.fromtimestamp(value, UTC) if isinstance(value, int | float) else None


def _aware(value: datetime | None) -> datetime | None:
    # Mongo returns naive UTC datetimes unless the client is tz_aware.
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


class BillingService:
    def __init__(
        self,
        *,
        database: AsyncDatabase,
        settings: BillingSettings,
        stripe: StripeClient,
    ) -> None:
        self._db = database
        self._tenants = TenantRepository(database)
        self._users = UserRepository(database)
        self._usage = UsageRepository(database)
        self._documents = DocumentRepository(database)
        self._settings = settings
        self._stripe = stripe

    def parse_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]:
        return self._stripe.parse_webhook(payload, signature)

    # -- plans ------------------------------------------------------------------

    async def _tenant(self, tenant_id: str) -> Document:
        tenant = await self._tenants.get(tenant_id)
        if tenant is None:
            raise NotFoundError("Account not found.")
        return tenant

    async def plans(self, principal: Principal) -> list[PlanOption]:
        tenant = await self._tenant(principal.tenant_id)
        return [
            PlanOption(
                name=name,
                display_name=plan.display_name,
                monthly_requests=plan.monthly_requests,
                purchasable=plan.stripe_price_id is not None,
                current=tenant["plan"] == name,
            )
            for name, plan in self._settings.plans.items()
        ]

    # -- Stripe sessions -------------------------------------------------------

    async def checkout(self, principal: Principal, plan_name: str) -> str:
        plan = self._settings.plans.get(plan_name)
        if plan is None:
            raise BadRequestError(f"Unknown plan '{plan_name}'.", details={"plans": list(self._settings.plans)})
        if plan.stripe_price_id is None:
            raise BadRequestError(f"The {plan.display_name} plan cannot be bought online.")
        tenant = await self._tenant(principal.tenant_id)
        billing = tenant.get("billing") or {}
        if billing.get("subscription_status") in ACTIVE_STATUSES:
            raise ConflictError("You already have a subscription. Change plans in the billing portal.")
        customer_id = await self._ensure_customer(principal, tenant)
        url = await self._stripe.create_checkout_session(
            customer_id=customer_id, price_id=plan.stripe_price_id, tenant_id=tenant["_id"], plan=plan_name
        )
        logger.info("Checkout session created | plan=%s", plan_name)
        return url

    async def portal(self, principal: Principal) -> str:
        tenant = await self._tenant(principal.tenant_id)
        customer_id = (tenant.get("billing") or {}).get("stripe_customer_id")
        if not customer_id:
            raise ConflictError("There is no billing account yet. Choose a plan first.")
        return await self._stripe.create_portal_session(customer_id=customer_id)

    async def _ensure_customer(self, principal: Principal, tenant: Document) -> str:
        existing = (tenant.get("billing") or {}).get("stripe_customer_id")
        if existing:
            return existing
        user = await self._users.get(tenant["_id"], principal.user_id or "")
        customer_id = await self._stripe.create_customer(
            tenant_id=tenant["_id"], name=tenant["name"], email=user["email"] if user else None
        )
        await self._tenants.set_billing(tenant["_id"], {"billing.stripe_customer_id": customer_id})
        return customer_id

    # -- Stripe webhooks -------------------------------------------------------

    async def handle_event(self, event: dict[str, Any]) -> str:
        """Apply one Stripe event. Returns what happened: applied, duplicate, ignored, stale or unmatched."""
        try:
            await self._db.stripe_events.insert_one(
                {"_id": event["id"], "type": event["type"], "received_at": utcnow()}
            )
        except DuplicateKeyError:
            return "duplicate"
        try:
            outcome = await self._apply(event)
        except Exception:
            # Let Stripe retry: forget that we saw it.
            await self._db.stripe_events.delete_one({"_id": event["id"]})
            raise
        logger.info("Stripe event | id=%s | type=%s | outcome=%s", event["id"], event["type"], outcome)
        metrics.STRIPE_EVENTS.labels(event["type"], outcome).inc()
        return outcome

    async def _apply(self, event: dict[str, Any]) -> str:
        kind = event["type"]
        obj = (event.get("data") or {}).get("object") or {}
        if kind == "checkout.session.completed":
            tenant_id = obj.get("client_reference_id") or (obj.get("metadata") or {}).get("tenant_id")
            if not tenant_id or not obj.get("customer") or await self._tenants.get(tenant_id) is None:
                return "unmatched"
            await self._tenants.set_billing(tenant_id, {"billing.stripe_customer_id": obj["customer"]})
            return "applied"
        if kind.startswith("customer.subscription."):
            return await self._apply_subscription(event, obj, deleted=kind == "customer.subscription.deleted")
        return "ignored"

    async def _apply_subscription(self, event: dict[str, Any], sub: dict[str, Any], *, deleted: bool) -> str:
        tenant = None
        if sub.get("customer"):
            tenant = await self._tenants.find_by_stripe_customer(sub["customer"])
        if tenant is None and (sub.get("metadata") or {}).get("tenant_id"):
            tenant = await self._tenants.get(sub["metadata"]["tenant_id"])
        if tenant is None:
            return "unmatched"

        billing = tenant.get("billing") or {}
        created = _ts(event.get("created"))
        last = _aware(billing.get("last_event_at"))
        if created and last and created < last:
            return "stale"

        items = ((sub.get("items") or {}).get("data")) or [{}]
        item = items[0]
        price_id = (item.get("price") or {}).get("id")
        status = "canceled" if deleted else sub.get("status")
        plan = self._settings.plan_for_price(price_id) if price_id else None

        values: dict[str, Any] = {
            "billing.stripe_customer_id": sub.get("customer") or billing.get("stripe_customer_id"),
            "billing.subscription_id": None if deleted else sub.get("id"),
            "billing.subscription_status": status,
            "billing.price_id": price_id,
            "billing.cancel_at_period_end": bool(sub.get("cancel_at_period_end")),
            # Newer Stripe API versions put the period on the item.
            "billing.current_period_start": _ts(sub.get("current_period_start") or item.get("current_period_start")),
            "billing.current_period_end": _ts(sub.get("current_period_end") or item.get("current_period_end")),
            "billing.last_event_at": created or utcnow(),
        }
        if deleted or status in ENDED_STATUSES:
            values["plan"] = self._settings.default_plan
        elif status in ACTIVE_STATUSES and plan is not None:
            values["plan"] = plan
        elif status in ACTIVE_STATUSES:
            logger.warning("Subscription price is not mapped to a plan | price=%s", price_id)
        await self._tenants.set_billing(tenant["_id"], values)
        return "applied"

    # -- usage and quota ---------------------------------------------------------

    def period(self, tenant: Document, now: datetime | None = None) -> tuple[datetime, datetime]:
        now = now or utcnow()
        billing = tenant.get("billing") or {}
        start = _aware(billing.get("current_period_start"))
        end = _aware(billing.get("current_period_end"))
        if billing.get("subscription_status") in ACTIVE_STATUSES and start and end and start <= now < end:
            return start, end
        return month_period(now)

    async def usage(self, tenant_id: str, tenant: Document | None = None) -> UsageTotals:
        tenant = tenant or await self._tenant(tenant_id)
        start, end = self.period(tenant)
        totals = await self._usage.totals(tenant_id, start, end)
        in_flight = await self._documents.requests_in_flight(tenant_id)
        limit = self._settings.plan(tenant["plan"]).monthly_requests
        return UsageTotals(
            period_start=start,
            period_end=end,
            requests_processed=totals["requests"],
            requests_in_progress=in_flight,
            requests_limit=limit,
            requests_remaining=None if limit is None else max(0, limit - totals["requests"] - in_flight),
            documents_processed=totals["documents"],
            pages_processed=totals["pages"],
        )

    async def breakdown(self, tenant_id: str, start: datetime, end: datetime) -> list[UsageDay]:
        return [UsageDay(**row) for row in await self._usage.breakdown(tenant_id, start, end)]

    async def ensure_quota(self, tenant_id: str, doc_type: str, document_id: str) -> None:
        """Raise 402 if one more extraction request would go past the plan."""
        if not self._settings.enforce_quotas:
            return
        document = await self._documents.get(tenant_id, doc_type, document_id)
        if document is None or document["status"] in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
            return  # 404 or already counted as in flight; the extraction service answers
        usage = await self.usage(tenant_id)
        if usage.requests_limit is None:
            return
        used = usage.requests_processed + usage.requests_in_progress
        if used + 1 > usage.requests_limit:
            metrics.QUOTA_REJECTIONS.inc()
            raise QuotaExceededError(
                details={
                    "requests_limit": usage.requests_limit,
                    "requests_used": used,
                    "period_end": usage.period_end.isoformat(),
                }
            )
