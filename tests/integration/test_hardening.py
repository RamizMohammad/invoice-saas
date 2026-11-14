"""Phase 8: encryption at rest, metrics, admin, retention, trace ids, and tenant isolation under load."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx2
from arq.jobs import Job
from pydantic import SecretStr

from src.common.config.settings import AdminSettings, MetricsSettings, RetentionSettings, SecuritySettings
from src.common.security.crypto import generate_key
from src.extraction.api.routes import build_extraction_service
from src.workers.worker import retention
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import auth, signup
from tests.integration.test_invoice_extraction import _run_worker, _tenant, _upload, engines


def _security() -> SecuritySettings:
    return SecuritySettings(encryption_keys={"k1": SecretStr(generate_key())}, active_key_id="k1")


def test_files_and_webhook_secrets_encrypted_at_rest(make_api, tmp_path):
    api = make_api(security=_security())
    tokens = signup(api, "enc@example.com")
    pdf = make_pdf("Tax Invoice", "Confidential")
    doc_id = _upload(api, tokens, pdf)

    (stored,) = [p for p in Path(api.app.state.resources.settings.storage.local_root).rglob("*") if p.is_file()]
    raw = stored.read_bytes()
    assert raw.startswith(b"EPX1") and b"%PDF" not in raw and b"Confidential" not in raw

    with engines(FakeEngine("gemini")):
        api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        assert _run_worker(api, _tenant(api, tokens), doc_id) == "SUCCESS"  # the worker reads it back

    hook = api.post("/api/webhooks", json={"url": "https://hooks.example.com/x"}, headers=auth(tokens)).json()
    record = api.portal.call(api.app.state.resources.mongo.database.webhook_endpoints.find_one, {"_id": hook["id"]})
    assert hook["secret"].startswith("whsec_") and record["secret"].startswith("enc:v1:")
    assert hook["secret"] not in json.dumps(record, default=str)
    assert hook["secret_hint"] == "…" + hook["secret"][-4:]


def test_metrics_endpoint(make_api):
    api = make_api(metrics=MetricsSettings(token=SecretStr("metrics-token")))
    tokens = signup(api, "metrics@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice"))
    with engines(FakeEngine("gemini")):
        api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        _run_worker(api, _tenant(api, tokens), doc_id)

    assert api.get("/metrics").status_code == 401
    body = api.get("/metrics", headers={"Authorization": "Bearer metrics-token"}).text
    assert 'http_requests_total{method="POST",route="/api/invoices/upload",status="201"}' in body
    assert 'route="/api/invoices/{document_id}/extract"' in body
    assert 'extractions_total{doc_type="invoice",engine="gemini",status="SUCCESS"}' in body
    assert f'tenant_pages_total{{tenant="{_tenant(api, tokens)}"}}' in body
    assert 'engine_attempts_total{engine="gemini",outcome="ok"}' in body


def test_admin_routes(make_api):
    plain = make_api()
    assert plain.get("/api/admin/tenants").status_code == 404

    api = make_api(admin=AdminSettings(token=SecretStr("ops-token")))
    ops = {"Authorization": "Bearer ops-token"}
    tokens = signup(api, "admin-a@example.com")
    tenant = _tenant(api, tokens)
    key = api.post("/api/api-keys", json={"name": "k"}, headers=auth(tokens)).json()["key"]

    assert api.get("/api/admin/tenants", headers=auth(tokens)).status_code == 401  # a tenant JWT is not enough
    listed = api.get("/api/admin/tenants", headers=ops).json()["items"]
    assert [t["id"] for t in listed] == [tenant]

    suspended = api.patch(f"/api/admin/tenants/{tenant}", json={"status": "suspended"}, headers=ops)
    assert suspended.status_code == 200 and suspended.json()["status"] == "suspended"
    assert api.get("/api/public/v1/extractions", headers={"X-API-Key": key}).status_code == 403
    assert api.patch(f"/api/admin/tenants/{tenant}", json={"plan": "nope"}, headers=ops).status_code == 400
    assert api.patch(f"/api/admin/tenants/{tenant}", json={"plan": "growth"}, headers=ops).json()["plan"] == "growth"

    stats = api.get("/api/admin/engine-stats?days=1", headers=ops)
    assert stats.status_code == 200 and set(stats.json()) == {"since", "runs", "attempts", "usage"}


def test_retention_removes_old_sources(make_api):
    api = make_api(retention=RetentionSettings(delete_source_after_days=0))
    tokens = signup(api, "retention@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice"))
    with engines(FakeEngine("gemini")):
        api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        _run_worker(api, _tenant(api, tokens), doc_id)

    resources = api.app.state.resources
    assert api.portal.call(retention, {"resources": resources}) == 1
    assert api.portal.call(retention, {"resources": resources}) == 0  # done once
    # Results survive; the original is gone, so a re-extract fails cleanly.
    assert api.get(f"/api/invoices/{doc_id}/fields", headers=auth(tokens)).status_code == 200
    with engines(FakeEngine("gemini")):
        api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        _run_worker(api, _tenant(api, tokens), doc_id)
    assert api.get(f"/api/invoices/{doc_id}", headers=auth(tokens)).json()["error"]["code"] == "source_missing"


def test_job_carries_the_request_trace_id(api):
    tokens = signup(api, "trace@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice"))
    with engines(FakeEngine("gemini")):
        response = api.post(
            f"/api/invoices/{doc_id}/extract", headers={**auth(tokens), "X-Request-ID": "trace-test-0001"}
        )
    job = Job(response.json()["job_id"], api.app.state.resources.queue.pool)
    info = api.portal.call(job.info)
    assert info.kwargs == {"trace_id": "trace-test-0001"}


def test_tenant_isolation_under_concurrent_load(api):
    tenants = [signup(api, f"load{n}@example.com", org=f"Org {n}") for n in range(8)]
    app = api.app

    async def scenario() -> list[tuple[dict, list[str]]]:
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:

            async def upload(tokens: dict, n: int) -> str:
                response = await client.post(
                    "/api/invoices/upload",
                    headers=auth(tokens),
                    files={"file": (f"{n}.pdf", make_pdf(f"Invoice {id(tokens)}-{n}"), "application/pdf")},
                )
                assert response.status_code == 201, response.text
                return response.json()["id"]

            ids = await asyncio.gather(*(upload(t, n) for t in tenants for n in range(6)))
            owned = [ids[i * 6 : (i + 1) * 6] for i in range(len(tenants))]

            async def probe(i: int) -> None:
                tokens = tenants[i]
                listing = (await client.get("/api/invoices?limit=100", headers=auth(tokens))).json()["items"]
                assert sorted(d["id"] for d in listing) == sorted(owned[i])
                other = owned[(i + 1) % len(tenants)]
                for doc_id in other:
                    assert (await client.get(f"/api/invoices/{doc_id}", headers=auth(tokens))).status_code == 404
                    assert (await client.delete(f"/api/invoices/{doc_id}", headers=auth(tokens))).status_code == 404

            await asyncio.gather(*(probe(i) for i in range(len(tenants))))
            return list(zip(tenants, owned, strict=True))

    pairs = api.portal.call(scenario)

    # Concurrent worker runs: every record lands in its own tenant.
    service = build_extraction_service(api.app.state.resources)
    tenant_ids = [_tenant(api, tokens) for tokens, _ in pairs]
    with engines(FakeEngine("gemini", delay=0.01)):
        for (tokens, owned), _ in zip(pairs, tenant_ids, strict=True):
            for doc_id in owned[:2]:
                api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))

        async def run_all() -> list:
            return await asyncio.gather(
                *(service.run(tid, doc) for (_, owned), tid in zip(pairs, tenant_ids, strict=True) for doc in owned[:2])
            )

        assert set(api.portal.call(run_all)) == {"SUCCESS"}

    database = api.app.state.resources.mongo.database
    for (_, owned), tid in zip(pairs, tenant_ids, strict=True):
        records = api.portal.call(lambda o=owned: database.extractions.find({"document_id": {"$in": o}}).to_list())
        assert len(records) == 2 and {r["tenant_id"] for r in records} == {tid}
