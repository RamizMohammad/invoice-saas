"""Phase 6 done-when: Stripe test-mode events change the plan, and a tenant over quota is blocked."""

from __future__ import annotations

import json
import time
from urllib.parse import parse_qsl

import httpx2
import pytest
from pydantic import SecretStr

from src.common.config.settings import BillingSettings, PlanSettings
from src.platform.billing.signing import signature_header
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import auth, signup
from tests.integration.test_invoice_extraction import _run_worker, _tenant, _upload, engines

WHSEC = "whsec_test_secret"


def _billing(**overrides) -> BillingSettings:
    values = {
        "stripe_secret_key": SecretStr("sk_test_123"),
        "stripe_webhook_secret": SecretStr(WHSEC),
        "plans": {
            "free": PlanSettings(display_name="Free", monthly_requests=2),
            "starter": PlanSettings(display_name="Starter", monthly_requests=1000, stripe_price_id="price_starter"),
            "enterprise": PlanSettings(display_name="Enterprise"),
        },
    }
    return BillingSettings(**{**values, **overrides})


class FakeStripe:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        form = dict(parse_qsl(request.content.decode()))
        self.calls.append((request.url.path, form))
        assert request.headers["Authorization"] == "Bearer sk_test_123"
        if request.url.path == "/v1/customers":
            return httpx2.Response(200, json={"id": "cus_123"})
        if request.url.path == "/v1/checkout/sessions":
            return httpx2.Response(200, json={"id": "cs_1", "url": "https://checkout.stripe.com/c/cs_1"})
        if request.url.path == "/v1/billing_portal/sessions":
            return httpx2.Response(200, json={"url": "https://billing.stripe.com/p/1"})
        return httpx2.Response(404, json={"error": {"type": "invalid_request_error"}})


def _send(api, event: dict, *, secret: str = WHSEC):
    body = json.dumps(event).encode()
    return api.post(
        "/api/public/webhooks/stripe",
        content=body,
        headers={"Stripe-Signature": signature_header(secret, body), "Content-Type": "application/json"},
    )


def _subscription_event(event_id: str, kind: str, status: str, *, created: int, price: str = "price_starter"):
    now = int(time.time())
    return {
        "id": event_id,
        "type": kind,
        "created": created,
        "data": {
            "object": {
                "id": "sub_1",
                "customer": "cus_123",
                "status": status,
                "cancel_at_period_end": False,
                "items": {
                    "data": [
                        {
                            "price": {"id": price},
                            "current_period_start": now - 86400,
                            "current_period_end": now + 29 * 86400,
                        }
                    ]
                },
            }
        },
    }


@pytest.fixture
def billing_api(make_api):
    api = make_api(billing=_billing())
    stripe = FakeStripe()
    api.app.state.resources.http_transport = httpx2.MockTransport(stripe)
    api.stripe = stripe
    return api


def test_checkout_webhooks_change_plan(billing_api):
    api = billing_api
    tokens = signup(api, "bill@example.com")
    plans = api.get("/api/billing/plans", headers=auth(tokens)).json()["items"]
    assert [(p["name"], p["purchasable"], p["current"]) for p in plans] == [
        ("free", False, True),
        ("starter", True, False),
        ("enterprise", False, False),
    ]
    assert api.post("/api/billing/portal", headers=auth(tokens)).status_code == 409
    assert api.post("/api/billing/checkout", json={"plan": "enterprise"}, headers=auth(tokens)).status_code == 400

    checkout = api.post("/api/billing/checkout", json={"plan": "starter"}, headers=auth(tokens))
    assert checkout.status_code == 200, checkout.text
    assert checkout.json()["url"].startswith("https://checkout.stripe.com/")
    (_, customer), (_, session) = api.stripe.calls
    assert customer["metadata[tenant_id]"] == _tenant(api, tokens)
    assert session["line_items[0][price]"] == "price_starter" and session["customer"] == "cus_123"
    assert session["mode"] == "subscription"

    now = int(time.time())
    assert (
        _send(api, _subscription_event("evt_1", "customer.subscription.created", "active", created=now)).json()[
            "outcome"
        ]
        == "applied"
    )
    me = api.get("/api/me", headers=auth(tokens)).json()
    assert me["plan"]["name"] == "starter" and me["plan"]["monthly_requests"] == 1000
    assert me["plan"]["subscription_status"] == "active"
    assert me["usage"]["requests_limit"] == 1000

    # Stripe retries and late deliveries change nothing.
    assert (
        _send(api, _subscription_event("evt_1", "customer.subscription.created", "active", created=now)).json()[
            "outcome"
        ]
        == "duplicate"
    )
    stale = _subscription_event("evt_0", "customer.subscription.updated", "canceled", created=now - 60)
    assert _send(api, stale).json()["outcome"] == "stale"
    # Already subscribed: plan changes go through the portal.
    assert api.post("/api/billing/checkout", json={"plan": "starter"}, headers=auth(tokens)).status_code == 409
    assert api.post("/api/billing/portal", headers=auth(tokens)).json()["url"].startswith("https://billing.stripe.com")

    deleted = _subscription_event("evt_2", "customer.subscription.deleted", "canceled", created=now + 5)
    assert _send(api, deleted).json()["outcome"] == "applied"
    assert api.get("/api/me", headers=auth(tokens)).json()["plan"]["name"] == "free"


def test_stripe_webhook_rejects_bad_signature(billing_api):
    response = _send(billing_api, {"id": "evt_x", "type": "ping"}, secret="whsec_wrong")
    assert response.status_code == 400
    unsigned = billing_api.post("/api/public/webhooks/stripe", content=b"{}")
    assert unsigned.status_code == 400


def test_quota_blocks_over_limit_tenant(billing_api):
    api = billing_api
    tokens = signup(api, "quota@example.com")
    tenant = _tenant(api, tokens)
    docs = [_upload(api, tokens, make_pdf(f"Invoice {n}")) for n in range(3)]

    with engines(FakeEngine("gemini")):
        assert api.post(f"/api/invoices/{docs[0]}/extract", headers=auth(tokens)).status_code == 202
        _run_worker(api, tenant, docs[0])
        # One request used, one in flight: the free plan's two requests are taken.
        assert api.post(f"/api/invoices/{docs[1]}/extract", headers=auth(tokens)).status_code == 202
        blocked = api.post(f"/api/invoices/{docs[2]}/extract", headers=auth(tokens))
        assert blocked.status_code == 402
        error = blocked.json()["error"]
        assert error["code"] == "quota_exceeded"
        assert error["details"]["requests_limit"] == 2 and error["details"]["requests_used"] == 2

        # The public API is blocked the same way.
        key = api.post("/api/api-keys", json={"name": "k"}, headers=auth(tokens)).json()["key"]
        public = api.post(
            "/api/public/v1/extractions",
            headers={"X-API-Key": key},
            files={"file": ("x.pdf", make_pdf("new one"), "application/pdf")},
        )
        assert public.status_code == 402
        _run_worker(api, tenant, docs[1])

    me = api.get("/api/me", headers=auth(tokens)).json()["usage"]
    assert me["requests_processed"] == 2 and me["documents_processed"] == 2 and me["pages_processed"] == 2
    assert me["requests_in_progress"] == 0 and me["requests_remaining"] == 0

    usage = api.get("/api/usage", headers=auth(tokens)).json()
    assert usage["current_period"]["requests_processed"] == 2
    (day,) = usage["breakdown"]
    assert day["engine"] == "gemini" and day["runs"] == 2 and day["pages"] == 2 and day["doc_type"] == "invoice"

    # Upgrading lifts the block.
    api.post("/api/billing/checkout", json={"plan": "starter"}, headers=auth(tokens))
    _send(api, _subscription_event("evt_up", "customer.subscription.created", "active", created=int(time.time())))
    with engines(FakeEngine("gemini")):
        assert api.post(f"/api/invoices/{docs[2]}/extract", headers=auth(tokens)).status_code == 202
