"""
Billing (Razorpay subscriptions).

    GET   /api/billing                 the plan, its subscription and the plans on sale
    POST  /api/billing/subscription    owner/admin: start buying a plan; returns what Checkout needs
    POST  /api/billing/verify          owner/admin: Checkout's success handler posts here
    POST  /api/billing/cancel          owner/admin: stop renewing at the end of the paid period
    POST  /api/billing/webhook         Razorpay only; signed with the webhook secret
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Header, Request

from src.accounts.api.deps import BillingServiceDep, CurrentCaller
from src.accounts.models.requests import UpgradeRequest, VerifyPaymentRequest
from src.accounts.models.responses import BillingInfo, SubscriptionCheckout

logger = logging.getLogger(__name__)
billing_router = APIRouter()


@billing_router.get("/billing", response_model=BillingInfo)
async def billing(caller: CurrentCaller, service: BillingServiceDep) -> BillingInfo:
    return service.info(caller)


@billing_router.post("/billing/subscription", response_model=SubscriptionCheckout, status_code=201)
async def upgrade(body: UpgradeRequest, caller: CurrentCaller, service: BillingServiceDep) -> SubscriptionCheckout:
    return await service.upgrade(caller, body.plan)


@billing_router.post("/billing/verify", response_model=BillingInfo)
async def verify(body: VerifyPaymentRequest, caller: CurrentCaller, service: BillingServiceDep) -> BillingInfo:
    return await service.verify(
        caller,
        payment_id=body.razorpay_payment_id,
        subscription_id=body.razorpay_subscription_id,
        signature=body.razorpay_signature,
    )


@billing_router.post("/billing/cancel", response_model=BillingInfo)
async def cancel(caller: CurrentCaller, service: BillingServiceDep) -> BillingInfo:
    return await service.cancel(caller)


@billing_router.post("/billing/webhook", include_in_schema=False)
async def webhook(
    request: Request,
    service: BillingServiceDep,
    x_razorpay_signature: str = Header(default=""),
    x_razorpay_event_id: str | None = Header(default=None),
) -> dict[str, str]:
    outcome = await service.webhook(await request.body(), signature=x_razorpay_signature, event_id=x_razorpay_event_id)
    return {"status": outcome}
