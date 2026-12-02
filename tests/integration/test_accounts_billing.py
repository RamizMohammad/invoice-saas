"""Razorpay subscriptions: upgrade through Checkout, then webhooks keep the plan in step."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from src.common.config import Environment
from tests.integration.conftest import REDIS, _database_from, _database_settings, bearer, login, signup

KEY_SECRET = "rzp-test-secret"
WEBHOOK_SECRET = "rzp-webhook-secret"


class FakeRazorpay:
    """Razorpay's subscription endpoints, in memory."""

    def __init__(self) -> None:
        self.subscriptions: dict[str, dict] = {}
        self.cancelled: list[tuple[str, int]] = []

    def handler(self, request):
        import httpx2

        assert request.headers["authorization"].startswith("Basic ")
        path = request.url.path.removeprefix("/v1")
        if request.method == "POST" and path == "/subscriptions":
            body = json.loads(request.content)
            sid = f"sub_{len(self.subscriptions) + 1:04d}"
            self.subscriptions[sid] = {
                "id": sid,
                "plan_id": body["plan_id"],
                "status": "created",
                "notes": body["notes"],
                "current_end": None,
                "short_url": f"https://rzp.io/i/{sid}",
            }
            return httpx2.Response(200, json=self.subscriptions[sid])
        sid = path.split("/")[2]
        if sid not in self.subscriptions:
            return httpx2.Response(400, json={"error": {"description": "The id provided does not exist"}})
        if path.endswith("/cancel"):
            at_end = json.loads(request.content)["cancel_at_cycle_end"]
            self.cancelled.append((sid, at_end))
            if not at_end:
                self.subscriptions[sid]["status"] = "cancelled"
        return httpx2.Response(200, json=self.subscriptions[sid])

    def pay(self, sid: str) -> dict[str, str]:
        """What Checkout's handler receives after a successful payment."""
        self.subscriptions[sid].update(status="active", current_end=1_767_225_600)
        payment_id = f"pay_{sid}"
        signature = hmac.new(KEY_SECRET.encode(), f"{payment_id}|{sid}".encode(), hashlib.sha256).hexdigest()
        return {
            "razorpay_payment_id": payment_id,
            "razorpay_subscription_id": sid,
            "razorpay_signature": signature,
        }


@pytest.fixture
def billing(accounts_template) -> Iterator[tuple[TestClient, FakeRazorpay]]:
    import httpx2

    from src.app.accounts.api import create_app
    from src.app.accounts.settings import (
        AccountsAppSettings,
        AccountsDatabaseSettings,
        AccountsSettings,
        RazorpaySettings,
    )
    from src.app.core.connections import AccountsResources

    fake = FakeRazorpay()
    with _database_from(accounts_template) as name:
        settings = AccountsSettings(
            _env_file=None,
            app=AccountsAppSettings(environment=Environment.TEST),
            database=AccountsDatabaseSettings(**_database_settings(name)),
            redis=REDIS,
            razorpay=RazorpaySettings(
                key_id="rzp_test_abc",
                key_secret=SecretStr(KEY_SECRET),
                webhook_secret=SecretStr(WEBHOOK_SECRET),
                plan_ids={"starter": "plan_starter", "pro": "plan_pro"},
            ),
        )
        resources = AccountsResources.from_settings(settings, razorpay_transport=httpx2.MockTransport(fake.handler))
        app = create_app(settings=settings, resources=resources)
        with TestClient(app) as client:
            client.portal.call(resources.redis.flushdb)
            yield client, fake


def _webhook(client, event: str, subscription: dict, event_id: str):
    body = json.dumps(
        {"entity": "event", "event": event, "payload": {"subscription": {"entity": subscription}}, "created_at": 1}
    ).encode()
    signature = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/api/billing/webhook",
        content=body,
        headers={
            "X-Razorpay-Signature": signature,
            "X-Razorpay-Event-Id": event_id,
            "Content-Type": "application/json",
        },
    )


def _upgrade(client, tokens, plan="starter") -> str:
    r = client.post("/api/billing/subscription", headers=bearer(tokens), json={"plan": plan})
    assert r.status_code == 201, r.text
    assert r.json()["key_id"] == "rzp_test_abc"
    return r.json()["subscription_id"]


def test_checkout_moves_the_account_to_the_plan_and_usage_follows(billing):
    client, fake = billing
    owner = signup(client, "owner@sharma.example.com")
    info = client.get("/api/billing", headers=bearer(owner)).json()
    assert info["enabled"] and info["plan"] == "free"
    assert {p["name"]: p["purchasable"] for p in info["plans"]} == {"free": False, "starter": True, "pro": True}

    sid = _upgrade(client, owner)
    assert fake.subscriptions[sid]["notes"]["plan"] == "starter"
    r = client.post("/api/billing/verify", headers=bearer(owner), json=fake.pay(sid))
    assert r.status_code == 200, r.text
    assert r.json()["plan"] == "starter" and r.json()["subscription_status"] == "active"
    assert client.get("/api/usage", headers=bearer(owner)).json()["documents_limit"] == 1000


def test_a_forged_signature_or_another_accounts_subscription_is_refused(billing):
    client, fake = billing
    owner = signup(client, "owner@sharma.example.com")
    other = signup(client, "owner@verma.example.com", org="Verma & Co")
    sid = _upgrade(client, other)

    paid = fake.pay(sid)
    assert client.post("/api/billing/verify", headers=bearer(owner), json=paid).status_code == 400
    forged = {**paid, "razorpay_signature": "0" * 64}
    assert client.post("/api/billing/verify", headers=bearer(other), json=forged).status_code == 400
    assert client.get("/api/billing", headers=bearer(other)).json()["plan"] == "free"


def test_members_cannot_buy_and_unknown_plans_are_refused(billing):
    client, _ = billing
    owner = signup(client, "owner@sharma.example.com")
    r = client.post(
        "/api/members",
        headers=bearer(owner),
        json={"email": "m@sharma.example.com", "name": "M", "password": "correct-horse-battery", "role": "member"},
    )
    assert r.status_code == 201
    member = login(client, "m@sharma.example.com")
    assert client.post("/api/billing/subscription", headers=bearer(member), json={"plan": "pro"}).status_code == 403
    assert client.post("/api/billing/subscription", headers=bearer(owner), json={"plan": "free"}).status_code == 400


def test_webhooks_activate_renew_halt_and_ignore_repeats(billing):
    client, fake = billing
    owner = signup(client, "owner@sharma.example.com")
    sid = _upgrade(client, owner, "pro")
    fake.subscriptions[sid].update(status="active", current_end=1_767_225_600)

    # Checkout closed before the verify call: the webhook alone activates the plan.
    assert _webhook(client, "subscription.activated", fake.subscriptions[sid], "evt_1").json() == {"status": "applied"}
    assert client.get("/api/billing", headers=bearer(owner)).json()["plan"] == "pro"
    assert _webhook(client, "subscription.activated", fake.subscriptions[sid], "evt_1").json() == {
        "status": "duplicate"
    }

    halted = {**fake.subscriptions[sid], "status": "halted"}
    assert _webhook(client, "subscription.halted", halted, "evt_2").json() == {"status": "applied"}
    info = client.get("/api/billing", headers=bearer(owner)).json()
    assert (info["plan"], info["subscription_status"]) == ("free", "halted")

    # A bad signature is refused before anything is read.
    r = client.post("/api/billing/webhook", content=b"{}", headers={"X-Razorpay-Signature": "nope"})
    assert r.status_code == 401


def test_cancel_runs_to_the_end_of_the_period_and_a_new_plan_replaces_the_old(billing):
    client, fake = billing
    owner = signup(client, "owner@sharma.example.com")
    first = _upgrade(client, owner, "starter")
    client.post("/api/billing/verify", headers=bearer(owner), json=fake.pay(first))

    # Upgrading to pro cancels the starter subscription at once.
    second = _upgrade(client, owner, "pro")
    assert client.post("/api/billing/verify", headers=bearer(owner), json=fake.pay(second)).json()["plan"] == "pro"
    assert fake.cancelled == [(first, 0)]
    # Late events for the replaced subscription change nothing.
    old = {**fake.subscriptions[first], "status": "cancelled"}
    _webhook(client, "subscription.cancelled", old, "evt_old")
    assert client.get("/api/billing", headers=bearer(owner)).json()["plan"] == "pro"

    r = client.post("/api/billing/cancel", headers=bearer(owner))
    assert r.json()["subscription_status"] == "cancelling" and r.json()["plan"] == "pro"
    assert fake.cancelled[-1] == (second, 1)
    ended = {**fake.subscriptions[second], "status": "cancelled"}
    _webhook(client, "subscription.cancelled", ended, "evt_end")
    assert client.get("/api/billing", headers=bearer(owner)).json()["plan"] == "free"


def test_billing_is_off_without_keys(accounts):
    owner = signup(accounts, "owner@sharma.example.com")
    assert accounts.get("/api/billing", headers=bearer(owner)).json()["enabled"] is False
    r = accounts.post("/api/billing/subscription", headers=bearer(owner), json={"plan": "starter"})
    assert r.status_code == 503
