"""
Billing and usage routes:

    GET  /api/billing/plans              plans from config, which one is current
    POST /api/billing/checkout           owners/admins: a Stripe Checkout URL for a plan
    POST /api/billing/portal             owners/admins: a Stripe customer-portal URL
    GET  /api/usage                      current-period totals and a per day / engine breakdown
    POST /api/public/webhooks/stripe     Stripe events, verified by signature (no auth)
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request

from src.common.auth.principal import Principal, Role
from src.common.context.request_context import RequestContext
from src.common.db.repository import utcnow
from src.common.errors.exceptions import BadRequestError
from src.common.resources import Resources
from src.platform.account.dependencies import CurrentUser, ResourcesDep, require_roles
from src.platform.billing.models import CheckoutRequest, PlanListResponse, RedirectResponse, UsageResponse
from src.platform.billing.service import BillingService
from src.platform.billing.stripe_client import STRIPE_SIGNATURE_HEADER, StripeClient

billing_router = APIRouter()
usage_router = APIRouter()
stripe_webhook_router = APIRouter()


def build_billing_service(resources: Resources) -> BillingService:
    settings = resources.settings.billing
    return BillingService(
        database=resources.mongo.database,
        settings=settings,
        stripe=StripeClient(settings, transport=resources.http_transport),
    )


def get_billing_service(resources: ResourcesDep) -> BillingService:
    return build_billing_service(resources)


ServiceDep = Annotated[BillingService, Depends(get_billing_service)]
Admin = Annotated[Principal, Depends(require_roles(Role.OWNER, Role.ADMIN))]


@billing_router.get("/plans", response_model=PlanListResponse)
async def list_plans(principal: CurrentUser, service: ServiceDep) -> PlanListResponse:
    return PlanListResponse(items=await service.plans(principal))


@billing_router.post("/checkout", response_model=RedirectResponse, summary="Start a Stripe Checkout for a plan")
async def checkout(body: CheckoutRequest, principal: Admin, service: ServiceDep) -> RedirectResponse:
    RequestContext.set_function_type("BILLING-CHECKOUT")
    return RedirectResponse(url=await service.checkout(principal, body.plan))


@billing_router.post("/portal", response_model=RedirectResponse, summary="Open the Stripe customer portal")
async def portal(principal: Admin, service: ServiceDep) -> RedirectResponse:
    return RedirectResponse(url=await service.portal(principal))


@usage_router.get("/usage", response_model=UsageResponse, summary="Usage by day and engine")
async def usage(
    principal: CurrentUser,
    service: ServiceDep,
    start: Annotated[datetime | None, Query(description="Default: 30 days ago")] = None,
    end: Annotated[datetime | None, Query(description="Default: now")] = None,
) -> UsageResponse:
    end = end or utcnow()
    start = start or end - timedelta(days=30)
    if start >= end or end - start > timedelta(days=366):
        raise BadRequestError("start must be before end, and the range at most a year.")
    return UsageResponse(
        current_period=await service.usage(principal.tenant_id),
        start=start,
        end=end,
        breakdown=await service.breakdown(principal.tenant_id, start, end),
    )


@stripe_webhook_router.post("/stripe", summary="Stripe webhook", include_in_schema=False)
async def stripe_webhook(
    request: Request,
    service: ServiceDep,
    signature: Annotated[str | None, Header(alias=STRIPE_SIGNATURE_HEADER)] = None,
) -> dict[str, str]:
    RequestContext.set_function_type("BILLING-WEBHOOK")
    payload = await request.body()
    event = service.parse_webhook(payload, signature)
    return {"received": "true", "outcome": await service.handle_event(event)}
