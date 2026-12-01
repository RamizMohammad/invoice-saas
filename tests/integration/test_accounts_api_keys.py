"""Customer API keys, the /v1 customer API and monthly document limits."""

from __future__ import annotations

import pytest

from src.extraction.models.outcome import EngineError
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import PASSWORD, bearer, engines, login, run_platform_worker, set_plan, signup


@pytest.fixture(autouse=True)
def _gemini():
    with engines(FakeEngine("gemini")):
        yield


def _key(client, tokens, name: str = "server") -> dict:
    response = client.post("/api/api-keys", headers=bearer(tokens), json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def _upload(client, headers: dict, data: bytes, prefix: str = "/v1"):
    return client.post(
        f"{prefix}/extractions",
        headers=headers,
        files={"file": ("invoice.pdf", data, "application/pdf")},
        data={"doc_type": "invoice"},
    )


def _account_id(client, tokens) -> str:
    return client.get("/api/me", headers=bearer(tokens)).json()["account"]["id"]


def test_owner_and_admin_manage_keys_and_members_cannot(platform):
    owner = signup(platform, "owner@a.example.com")
    platform.post(
        "/api/members",
        headers=bearer(owner),
        json={"email": "member@a.example.com", "name": "M", "password": PASSWORD},
    )
    member = login(platform, "member@a.example.com")

    created = _key(platform, owner, "billing server")
    assert created["key"].startswith(created["prefix"] + "_")
    listed = platform.get("/api/api-keys", headers=bearer(owner)).json()["items"]
    assert [k["name"] for k in listed] == ["billing server"]
    assert "key" not in listed[0]  # shown once, at creation

    assert platform.post("/api/api-keys", headers=bearer(member), json={"name": "x"}).status_code == 403
    assert platform.get("/api/api-keys", headers=bearer(member)).status_code == 403


def test_customer_api_uploads_into_the_keys_account(platform):
    owner = signup(platform, "owner@a.example.com")
    key = _key(platform, owner)
    headers = {"X-API-Key": key["key"]}

    created = _upload(platform, headers, make_pdf("Tax Invoice", "Invoice No: API-1"))
    assert created.status_code == 202, created.text
    body = created.json()
    assert body["api_key_id"] == key["id"]
    assert body["uploaded_by"] is None

    run_platform_worker(platform, body["id"])
    assert platform.get(f"/v1/extractions/{body['id']}", headers=headers).json()["status"] == "completed"
    # The dashboard sees the same extraction.
    dashboard = platform.get("/api/extractions", headers=bearer(owner)).json()["items"]
    assert [item["id"] for item in dashboard] == [body["id"]]
    # Last use is recorded.
    assert platform.get("/api/api-keys", headers=bearer(owner)).json()["items"][0]["last_used_at"] is not None


def test_keys_only_reach_their_own_account(platform):
    a = signup(platform, "owner@a.example.com", org="A")
    b = signup(platform, "owner@b.example.com", org="B")
    a_key, b_key = _key(platform, a)["key"], _key(platform, b)["key"]
    extraction_id = _upload(platform, {"X-API-Key": a_key}, make_pdf("Tax Invoice", "Invoice No: A-ONLY")).json()["id"]

    assert platform.get(f"/v1/extractions/{extraction_id}", headers={"X-API-Key": b_key}).status_code == 404
    assert platform.delete(f"/v1/extractions/{extraction_id}", headers={"X-API-Key": b_key}).status_code == 404
    assert platform.get("/v1/extractions", headers={"X-API-Key": b_key}).json()["items"] == []
    # A key can delete in its own account.
    assert platform.delete(f"/v1/extractions/{extraction_id}", headers={"X-API-Key": a_key}).status_code == 204


def test_bad_revoked_and_wrong_kind_of_credentials(platform):
    owner = signup(platform, "owner@a.example.com")
    key = _key(platform, owner)
    prefix_only = key["prefix"] + "_" + "x" * 40

    for headers in ({}, {"X-API-Key": "nonsense"}, {"X-API-Key": prefix_only}, bearer(owner)):
        assert platform.get("/v1/extractions", headers=headers).status_code == 401
    # And an API key is not a dashboard login.
    assert platform.get("/api/extractions", headers={"X-API-Key": key["key"]}).status_code == 401

    assert platform.delete(f"/api/api-keys/{key['id']}", headers=bearer(owner)).status_code == 204
    assert platform.get("/v1/extractions", headers={"X-API-Key": key["key"]}).status_code == 401
    assert platform.delete(f"/api/api-keys/{key['id']}", headers=bearer(owner)).status_code == 404


def test_monthly_limit_counts_documents_not_duplicates(platform):
    owner = signup(platform, "owner@a.example.com")
    set_plan(platform, _account_id(platform, owner), "tiny")  # 2 documents a month
    headers = {"X-API-Key": _key(platform, owner)["key"]}

    first = make_pdf("Tax Invoice", "Invoice No: L-1", pages=3)
    assert _upload(platform, headers, first).status_code == 202
    assert _upload(platform, headers, first).status_code == 200  # duplicate: not counted
    assert (
        _upload(platform, bearer(owner), make_pdf("Tax Invoice", "Invoice No: L-2"), prefix="/api").status_code == 202
    )

    refused = _upload(platform, headers, make_pdf("Tax Invoice", "Invoice No: L-3"))
    assert refused.status_code == 402
    error = refused.json()["error"]
    assert error["code"] == "usage_limit_reached"
    assert error["details"]["documents_limit"] == 2

    usage = platform.get("/v1/usage", headers=headers).json()
    assert usage["plan"] == "tiny"
    assert (usage["documents_used"], usage["documents_limit"], usage["documents_remaining"]) == (2, 2, 0)
    assert usage["pages_used"] == 4
    assert platform.get("/api/usage", headers=bearer(owner)).json() == usage


def test_failed_extraction_is_refunded_when_replaced(platform):
    owner = signup(platform, "owner@a.example.com")
    set_plan(platform, _account_id(platform, owner), "tiny")
    data = make_pdf("Tax Invoice", "Invoice No: REFUND")
    with engines(FakeEngine("gemini", raises=EngineError("gemini_quota_exceeded", "Gemini API quota exceeded."))):
        failed = _upload(platform, bearer(owner), data, prefix="/api").json()["id"]
        run_platform_worker(platform, failed)

    with engines(FakeEngine("gemini")):
        assert _upload(platform, bearer(owner), data, prefix="/api").status_code == 202
    assert platform.get("/api/usage", headers=bearer(owner)).json()["documents_used"] == 1


def test_unlimited_plan_and_service_errors_release_the_slot(platform):
    owner = signup(platform, "owner@a.example.com")
    account_id = _account_id(platform, owner)
    set_plan(platform, account_id, "unlimited")
    assert platform.get("/api/usage", headers=bearer(owner)).json()["documents_limit"] is None

    set_plan(platform, account_id, "tiny")
    bad_type = platform.post(
        "/api/extractions",
        headers=bearer(owner),
        files={"file": ("x.pdf", make_pdf("Tax Invoice"), "application/pdf")},
        data={"doc_type": "passport"},
    )
    assert bad_type.status_code == 400
    # A refused upload does not use up the allowance.
    assert platform.get("/api/usage", headers=bearer(owner)).json()["documents_used"] == 0
