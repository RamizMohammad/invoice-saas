"""Phase 5 done-when: an API-key client completes the loop by polling and by webhook."""

from __future__ import annotations

import json

import httpx2

from src.webhooks.api.routes import build_webhook_service
from src.webhooks.signing import verify_signature
from tests.factories import make_einvoice_qr_png, make_pdf, make_pdf_with_image
from tests.fakes import FakeEngine
from tests.integration.conftest import auth, signup
from tests.integration.test_invoice_extraction import _run_worker, _tenant, engines

BASE = "/api/public/v1"


def _api_key(api, tokens) -> dict[str, str]:
    created = api.post("/api/api-keys", json={"name": "integration"}, headers=auth(tokens)).json()
    return {"X-API-Key": created["key"]}


def _post(api, key, data: bytes, **headers):
    return api.post(
        f"{BASE}/extractions",
        headers={**key, **headers},
        files={"file": ("bill.pdf", data, "application/pdf")},
        data={"doc_type": "invoice"},
    )


class Receiver:
    """A webhook endpoint: records what it was sent, answers with the queued status codes."""

    def __init__(self, *codes: int) -> None:
        self.codes = list(codes) or [200]
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return httpx2.Response(self.codes.pop(0) if len(self.codes) > 1 else self.codes[0])


def _deliver_all(api, tenant: str) -> list[str]:
    resources = api.app.state.resources
    service = build_webhook_service(resources)
    pending = api.portal.call(
        lambda: resources.mongo.database.webhook_deliveries.find({"tenant_id": tenant, "status": "pending"}).to_list()
    )
    return [api.portal.call(service.deliver, tenant, d["_id"]) for d in pending]


def test_poll_loop_with_api_key(api):
    tokens = signup(api, "dev-poll@example.com")
    key = _api_key(api, tokens)
    pdf = make_pdf_with_image(make_einvoice_qr_png(), "Tax Invoice")
    with engines(FakeEngine("gemini")):
        created = _post(api, key, pdf)
        assert created.status_code == 202, created.text
        body = created.json()
        assert body["object"] == "extraction" and body["status"] == "queued" and body["result"] is None
        extraction_id = body["id"]

        assert api.get(f"{BASE}/extractions/{extraction_id}", headers=key).json()["status"] == "queued"
        _run_worker(api, _tenant(api, tokens), extraction_id)

    done = api.get(f"{BASE}/extractions/{extraction_id}", headers=key).json()
    assert done["status"] == "completed"
    assert done["result"]["status"] == "SUCCESS"
    assert done["result"]["fields"]["invoice.invoice_number"]["source"] == "qr"
    assert 0 <= done["result"]["fields"]["supplier.name"]["confidence"] <= 1
    assert done["result"]["line_items"]

    listed = api.get(f"{BASE}/extractions", headers=key).json()
    assert [item["id"] for item in listed["items"]] == [extraction_id]
    export = api.get(f"{BASE}/extractions/{extraction_id}/export?format=csv", headers=key)
    assert export.status_code == 200 and export.headers["content-type"].startswith("text/csv")

    # The same file again is not extracted (or billed) again.
    again = _post(api, key, pdf)
    assert again.status_code == 200 and again.json()["id"] == extraction_id


def test_webhook_loop_signed_and_retried(api):
    tokens = signup(api, "dev-hook@example.com")
    key = _api_key(api, tokens)
    tenant = _tenant(api, tokens)
    receiver = Receiver(500, 200)
    api.app.state.resources.http_transport = httpx2.MockTransport(receiver)

    hook = api.post("/api/webhooks", json={"url": "https://hooks.example.com/ocr"}, headers=auth(tokens))
    assert hook.status_code == 201, hook.text
    secret = hook.json()["secret"]
    assert secret.startswith("whsec_")
    assert "secret" not in api.get("/api/webhooks", headers=auth(tokens)).json()["items"][0]

    with engines(FakeEngine("gemini")):
        extraction_id = _post(api, key, make_pdf("Tax Invoice")).json()["id"]
        _run_worker(api, tenant, extraction_id)

    # First attempt gets a 500 and is scheduled again; the retry succeeds.
    assert _deliver_all(api, tenant) == ["pending"]
    assert _deliver_all(api, tenant) == ["succeeded"]
    first, second = receiver.requests
    assert first.content == second.content
    assert second.headers["X-Webhook-Event"] == "extraction.completed"
    assert verify_signature(secret, second.content, second.headers["X-Webhook-Signature"])
    event = json.loads(second.content)
    assert event["data"]["extraction"]["id"] == extraction_id
    assert event["data"]["extraction"]["status"] == "completed"

    deliveries = api.get(f"/api/webhooks/{hook.json()['id']}/deliveries", headers=auth(tokens)).json()["items"]
    assert deliveries[0]["status"] == "succeeded"
    assert [a["status_code"] for a in deliveries[0]["attempts"]] == [500, 200]


def test_failed_extraction_sends_failed_event(api):
    from src.extraction.engines.base import EngineError

    tokens = signup(api, "dev-fail@example.com")
    key = _api_key(api, tokens)
    tenant = _tenant(api, tokens)
    receiver = Receiver(204)
    api.app.state.resources.http_transport = httpx2.MockTransport(receiver)
    api.post(
        "/api/webhooks",
        json={"url": "https://hooks.example.com/f", "events": ["extraction.failed"]},
        headers=auth(tokens),
    )
    with engines(FakeEngine("gemini", raises=EngineError("gemini_quota_exceeded", "quota"))):
        extraction_id = _post(api, key, make_pdf("Tax Invoice", "F")).json()["id"]
        _run_worker(api, tenant, extraction_id)
    assert _deliver_all(api, tenant) == ["succeeded"]
    payload = json.loads(receiver.requests[0].content)
    assert payload["type"] == "extraction.failed"
    assert payload["data"]["extraction"]["error"]["code"] == "gemini_quota_exceeded"
    polled = api.get(f"{BASE}/extractions/{extraction_id}", headers=key).json()
    assert polled["status"] == "failed" and polled["result"] is None


def test_idempotency_key(api):
    tokens = signup(api, "dev-idem@example.com")
    key = _api_key(api, tokens)
    pdf = make_pdf("A")
    with engines(FakeEngine("gemini")):
        first = _post(api, key, pdf, **{"Idempotency-Key": "order-1"})
        replay = _post(api, key, pdf, **{"Idempotency-Key": "order-1"})
        reused = _post(api, key, make_pdf("B"), **{"Idempotency-Key": "order-1"})
    assert first.status_code == 202
    assert replay.status_code == 202 and replay.headers["Idempotent-Replayed"] == "true"
    assert replay.json() == first.json()
    assert reused.status_code == 422 and reused.json()["error"]["code"] == "idempotency_key_reused"


def test_public_api_auth_and_isolation(api):
    owner = signup(api, "dev-a@example.com")
    other = signup(api, "dev-b@example.com", org="Other")
    with engines(FakeEngine("gemini")):
        extraction_id = _post(api, _api_key(api, owner), make_pdf("Tax Invoice")).json()["id"]
    assert api.get(f"{BASE}/extractions/{extraction_id}").status_code == 401
    # A dashboard JWT is not an API key.
    assert api.get(f"{BASE}/extractions/{extraction_id}", headers=auth(owner)).status_code == 401
    assert api.get(f"{BASE}/extractions/{extraction_id}", headers=_api_key(api, other)).status_code == 404
    bad_type = api.post(
        f"{BASE}/extractions",
        headers=_api_key(api, owner),
        files={"file": ("x.pdf", make_pdf("x"), "application/pdf")},
        data={"doc_type": "nope"},
    )
    assert bad_type.status_code == 400 and bad_type.json()["error"]["details"]["supported"] == [
        "bank_statement",
        "invoice",
        "payment_advice",
    ]


def test_versioned_openapi(api):
    spec = api.get(f"{BASE}/openapi.json").json()
    assert spec["info"]["version"] == "v1"
    assert set(spec["paths"]) == {"/extractions", "/extractions/{extraction_id}", "/extractions/{extraction_id}/export"}
    assert api.get(f"{BASE}/docs").status_code == 200


def test_webhook_admin_routes(api):
    tokens = signup(api, "dev-admin@example.com")
    hook = api.post("/api/webhooks", json={"url": "https://hooks.example.com/a"}, headers=auth(tokens)).json()
    rotated = api.post(f"/api/webhooks/{hook['id']}/rotate-secret", headers=auth(tokens)).json()
    assert rotated["secret"] != hook["secret"]
    patched = api.patch(f"/api/webhooks/{hook['id']}", json={"active": False}, headers=auth(tokens)).json()
    assert patched["active"] is False
    assert (
        api.post("/api/webhooks", json={"url": "https://h.example.com", "events": []}, headers=auth(tokens)).status_code
        == 422
    )
    assert api.delete(f"/api/webhooks/{hook['id']}", headers=auth(tokens)).status_code == 204
