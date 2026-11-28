"""Encryption at rest, retention, and concurrent load."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx2
from pydantic import SecretStr

from src.common.config.settings import RetentionSettings, SecuritySettings
from src.common.security.crypto import generate_key
from src.extraction.services.factory import build_extraction_service
from src.worker import retention
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import create, engines, run_worker


def _security() -> SecuritySettings:
    return SecuritySettings(encryption_keys={"k1": SecretStr(generate_key())}, active_key_id="k1")


def test_files_encrypted_at_rest(make_api):
    api = make_api(security=_security())
    pdf = make_pdf("Tax Invoice", "Confidential")
    with engines(FakeEngine("gemini")):
        doc_id = create(api, pdf).json()["id"]

        (stored,) = [p for p in Path(api.app.state.resources.settings.storage.local_root).rglob("*") if p.is_file()]
        raw = stored.read_bytes()
        assert raw.startswith(b"EPX1") and b"%PDF" not in raw and b"Confidential" not in raw

        assert run_worker(api, doc_id) == "SUCCESS"  # the worker reads it back


def test_retention_removes_old_sources(make_api):
    api = make_api(retention=RetentionSettings(delete_source_after_days=0))
    data = make_pdf("Tax Invoice")
    with engines(FakeEngine("gemini", raises=TimeoutError())):
        doc_id = create(api, data).json()["id"]
        run_worker(api, doc_id)  # fails, so the same upload re-queues it below

    resources = api.app.state.resources
    assert api.portal.call(retention, {"resources": resources}) == 1
    assert api.portal.call(retention, {"resources": resources}) == 0  # done once
    # The document stays; its original is gone, so a re-extract fails cleanly.
    with engines(FakeEngine("gemini")):
        assert create(api, data).json()["id"] == doc_id
        run_worker(api, doc_id)
    assert api.get(f"/v1/extractions/{doc_id}").json()["error"]["code"] == "source_missing"


def test_concurrent_uploads_and_runs(api):
    app = api.app

    async def upload_all() -> list[str]:
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:

            async def upload(n: int) -> str:
                response = await client.post(
                    "/v1/extractions",
                    files={"file": (f"{n}.pdf", make_pdf(f"Invoice {n}"), "application/pdf")},
                    data={"doc_type": "invoice"},
                )
                assert response.status_code == 202, response.text
                return response.json()["id"]

            return await asyncio.gather(*(upload(n) for n in range(24)))

    with engines(FakeEngine("gemini", delay=0.01)):
        ids = api.portal.call(upload_all)
        assert len(set(ids)) == 24
        service = build_extraction_service(app.state.resources)

        async def run_all() -> list:
            return await asyncio.gather(*(service.run(doc_id) for doc_id in ids))

        assert set(api.portal.call(run_all)) == {"SUCCESS"}

    listing = api.get("/v1/extractions?limit=100&status=completed").json()["items"]
    assert sorted(item["id"] for item in listing) == sorted(ids)
