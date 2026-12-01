"""The accounts app's /api/extractions: ownership, per-account duplicates, roles, forwarding."""

from __future__ import annotations

import pytest

from src.extraction.models.outcome import EngineError
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import PASSWORD, bearer, engines, login, row, run_platform_worker, signup


@pytest.fixture(autouse=True)
def _gemini():
    with engines(FakeEngine("gemini")):
        yield


def upload(client, tokens, data: bytes, filename: str = "invoice.pdf"):
    return client.post(
        "/api/extractions",
        headers=bearer(tokens),
        files={"file": (filename, data, "application/pdf")},
        data={"doc_type": "invoice"},
    )


def _add_member(client, owner, email: str, role: str = "member") -> dict:
    response = client.post(
        "/api/members",
        headers=bearer(owner),
        json={"email": email, "name": "M", "password": PASSWORD, "role": role},
    )
    assert response.status_code == 201, response.text
    return login(client, email)


def test_upload_run_and_read_back(platform):
    owner = signup(platform, "owner@a.example.com")
    created = upload(platform, owner, make_pdf("Tax Invoice", "Invoice No: A-1"))
    assert created.status_code == 202, created.text
    body = created.json()
    me = platform.get("/api/me", headers=bearer(owner)).json()
    assert body["uploaded_by"] == me["user"]["id"]
    assert body["status"] == "queued"

    assert run_platform_worker(platform, body["id"]) == "SUCCESS"
    done = platform.get(f"/api/extractions/{body['id']}", headers=bearer(owner)).json()
    assert done["status"] == "completed"
    assert done["uploaded_by"] == me["user"]["id"]

    listed = platform.get("/api/extractions", headers=bearer(owner)).json()
    assert [item["id"] for item in listed["items"]] == [body["id"]]
    assert listed["items"][0]["status"] == "completed"

    exported = platform.get(f"/api/extractions/{body['id']}/export?format=csv", headers=bearer(owner))
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    assert "attachment" in exported.headers["content-disposition"]

    assert platform.get("/api/doc-types", headers=bearer(owner)).status_code == 200


def test_other_accounts_get_404_for_everything(platform):
    a = signup(platform, "owner@a.example.com", org="A")
    b = signup(platform, "owner@b.example.com", org="B")
    extraction_id = upload(platform, a, make_pdf("Tax Invoice", "Invoice No: SECRET")).json()["id"]
    run_platform_worker(platform, extraction_id)

    url = f"/api/extractions/{extraction_id}"
    assert platform.get(url, headers=bearer(b)).status_code == 404
    assert platform.patch(f"{url}/fields", headers=bearer(b), json={"fields": {"po_number": "X"}}).status_code == 404
    assert platform.get(f"{url}/export", headers=bearer(b)).status_code == 404
    assert platform.delete(url, headers=bearer(b)).status_code == 404
    assert platform.get("/api/extractions", headers=bearer(b)).json()["items"] == []
    # Same answer as an id that does not exist at all.
    assert platform.get("/api/extractions/doc_000000000000000000000000", headers=bearer(b)).status_code == 404
    # And it is still there for its owner.
    assert platform.get(url, headers=bearer(a)).status_code == 200


def test_same_file_is_shared_within_an_account_but_not_across(platform):
    a = signup(platform, "owner@a.example.com", org="A")
    a_member = _add_member(platform, a, "member@a.example.com")
    b = signup(platform, "owner@b.example.com", org="B")
    data = make_pdf("Tax Invoice", "Invoice No: SAME-1")

    first = upload(platform, a, data).json()
    again = upload(platform, a_member, data, filename="copy.pdf")
    assert again.status_code == 200
    assert again.json()["id"] == first["id"]

    other = upload(platform, b, data)
    assert other.status_code == 202
    assert other.json()["id"] != first["id"]

    # A correction in account B does not reach account A's copy.
    run_platform_worker(platform, first["id"])
    run_platform_worker(platform, other.json()["id"])
    fix = {"fields": {"invoice.invoice_number": "B-ONLY"}}
    assert (
        platform.patch(f"/api/extractions/{other.json()['id']}/fields", headers=bearer(b), json=fix).status_code == 200
    )
    mine = platform.get(f"/api/extractions/{first['id']}", headers=bearer(a)).json()
    assert mine["result"]["fields"]["invoice.invoice_number"]["value"] != "B-ONLY"


def test_failed_duplicate_starts_a_fresh_extraction(platform):
    owner = signup(platform, "owner@a.example.com")
    data = make_pdf("Tax Invoice", "Invoice No: RETRY")
    with engines(FakeEngine("gemini", raises=EngineError("gemini_quota_exceeded", "Gemini API quota exceeded."))):
        first = upload(platform, owner, data).json()["id"]
        assert run_platform_worker(platform, first) == "ERROR"

    with engines(FakeEngine("gemini")):
        retry = upload(platform, owner, data)
        assert retry.status_code == 202
        assert retry.json()["id"] != first
        assert platform.get(f"/api/extractions/{first}", headers=bearer(owner)).status_code == 404
        assert run_platform_worker(platform, retry.json()["id"]) == "SUCCESS"


def test_only_owners_and_admins_delete(platform):
    owner = signup(platform, "owner@a.example.com")
    admin = _add_member(platform, owner, "admin@a.example.com", "admin")
    member = _add_member(platform, owner, "member@a.example.com")
    extraction_id = upload(platform, member, make_pdf("Tax Invoice", "Invoice No: DEL")).json()["id"]
    url = f"/api/extractions/{extraction_id}"

    assert platform.delete(url, headers=bearer(member)).status_code == 403
    assert platform.delete(url, headers=bearer(admin)).status_code == 204
    assert platform.get(url, headers=bearer(owner)).status_code == 404
    # Gone from the extraction service too, not only from the ownership table.
    extraction_db_row = row_in_extraction_service(platform, extraction_id)
    assert extraction_db_row["active"] is False


def test_list_pages_by_cursor(platform):
    owner = signup(platform, "owner@a.example.com")
    ids = [upload(platform, owner, make_pdf("Tax Invoice", f"Invoice No: P-{n}")).json()["id"] for n in range(3)]
    first = platform.get("/api/extractions?limit=2", headers=bearer(owner)).json()
    assert [i["id"] for i in first["items"]] == ids[:0:-1]
    second = platform.get(f"/api/extractions?limit=2&cursor={first['next_cursor']}", headers=bearer(owner)).json()
    assert [i["id"] for i in second["items"]] == ids[:1]
    assert second["next_cursor"] is None


def test_extraction_service_down_is_503(accounts):
    owner = signup(accounts, "owner@a.example.com")
    response = upload(accounts, owner, make_pdf("Tax Invoice"))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
    # Nothing was recorded as owned.
    assert accounts.get("/api/extractions", headers=bearer(owner)).json()["items"] == []


def test_errors_from_the_extraction_service_pass_through(platform):
    owner = signup(platform, "owner@a.example.com")
    response = platform.post(
        "/api/extractions",
        headers=bearer(owner),
        files={"file": ("x.pdf", make_pdf("Tax Invoice"), "application/pdf")},
        data={"doc_type": "passport"},
    )
    assert response.status_code == 400
    assert "Unknown document type" in response.json()["error"]["message"]


def row_in_extraction_service(client, extraction_id: str) -> dict:
    class _View:  # row() expects an object whose app holds the resources
        app = client.extraction_app
        portal = client.portal

    return row(_View, "documents", id=extraction_id)
