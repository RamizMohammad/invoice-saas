from __future__ import annotations

from contextlib import contextmanager

import pytest

from src.document_types.invoice.extraction.pipeline import InvoiceExtractor
from src.document_types.invoice.qr.file_processor import FileProcessor
from src.engine.extraction.api.routes import build_extraction_service
from src.engine.extraction.engines.base import EngineError
from src.engine.extraction.engines.router import EngineRouter, EngineSlot
from src.engine.extraction.registry import override_extractor
from tests.factories import make_einvoice_qr_png, make_pdf, make_pdf_with_image
from tests.fakes import FakeEngine
from tests.integration.conftest import auth, signup


@contextmanager
def engines(*fakes: FakeEngine):
    extractor = InvoiceExtractor(
        EngineRouter([EngineSlot(fake, 5) for fake in fakes]), FileProcessor(pdf_dpi=100), default_confidence=0.85
    )
    with override_extractor("invoice", extractor):
        yield


def _upload(api, tokens, data: bytes) -> str:
    response = api.post(
        "/api/invoices/upload", headers=auth(tokens), files={"file": ("invoice.pdf", data, "application/pdf")}
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


def _run_worker(api, tenant_id: str, document_id: str):
    """What the arq task does, without a worker process."""
    service = build_extraction_service(api.app.state.resources)
    return api.portal.call(service.run, tenant_id, document_id)


def _tenant(api, tokens) -> str:
    return api.get("/api/me", headers=auth(tokens)).json()["tenant"]["id"]


def _db(api):
    return api.app.state.resources.mongo.database


def test_extract_queue_run_and_read_fields(api):
    tokens = signup(api, "extract@example.com")
    doc_id = _upload(api, tokens, make_pdf_with_image(make_einvoice_qr_png(), "Tax Invoice"))

    with engines(FakeEngine("gemini")):
        queued = api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        assert queued.status_code == 202, queued.text
        body = queued.json()
        assert body["status"] == "queued"
        assert body["job_id"] == f"extract-{doc_id}-1"
        assert body["already_queued"] is False

        # Asking again while queued starts nothing new.
        again = api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens)).json()
        assert again["already_queued"] is True and again["job_id"] == body["job_id"]

        # The job is really on the arq queue.
        queue = api.app.state.resources.queue
        assert api.portal.call(queue.pool.exists, f"arq:job:{body['job_id']}") == 1

        not_ready = api.get(f"/api/invoices/{doc_id}/fields", headers=auth(tokens))
        assert not_ready.status_code == 409

        assert _run_worker(api, _tenant(api, tokens), doc_id) == "SUCCESS"

    detail = api.get(f"/api/invoices/{doc_id}", headers=auth(tokens)).json()
    assert detail["status"] == "extracted"
    assert detail["latest_extraction_id"].startswith("ext_")

    fields = api.get(f"/api/invoices/{doc_id}/fields", headers=auth(tokens))
    assert fields.status_code == 200, fields.text
    data = fields.json()
    assert data["status"] == "SUCCESS"
    assert data["engine"] == "gemini"
    assert data["engine_attempts"][0]["outcome"] == "ok"
    assert data["fields"]["invoice.invoice_number"] == {
        "value": "INV/QR/001",
        "confidence": 0.99,
        "source": "qr",
        "original": None,
    }
    assert data["revision"] == 0 and data["corrections"] == []
    assert data["fields"]["supplier.name"]["confidence"] == 0.85
    assert data["line_items"][0]["description"]["value"].startswith("SUPREME KRAFT")
    assert data["result"]["invoice"]["invoice_total"] == 11800
    assert "error" not in data and "detail" not in str(data["engine_attempts"])

    usage = api.portal.call(_db(api).usage_events.find_one, {"document_id": doc_id})
    assert usage["pages"] == 1 and usage["billable"] is True and usage["engine"] == "gemini"


def test_failed_extraction_and_retry(api):
    tokens = signup(api, "fail@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice", "Invoice No: F-1"))
    tenant = _tenant(api, tokens)

    with engines(FakeEngine("gemini", raises=EngineError("gemini_quota_exceeded", "Gemini API quota exceeded."))):
        api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        assert _run_worker(api, tenant, doc_id) == "ERROR"

    detail = api.get(f"/api/invoices/{doc_id}", headers=auth(tokens)).json()
    assert detail["status"] == "failed"
    assert detail["error"]["code"] == "gemini_quota_exceeded"
    fields = api.get(f"/api/invoices/{doc_id}/fields", headers=auth(tokens))
    assert fields.status_code == 409
    assert fields.json()["error"]["details"]["error_code"] == "gemini_quota_exceeded"

    # No engine produced anything, so there is no usage to record.
    assert api.portal.call(_db(api).usage_events.count_documents, {"document_id": doc_id}) == 0
    record = api.portal.call(_db(api).extractions.find_one, {"document_id": doc_id})
    assert record["status"] == "ERROR" and record["error"]["code"] == "gemini_quota_exceeded"

    with engines(FakeEngine("gemini")):
        retry = api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens)).json()
        assert retry["job_id"] == f"extract-{doc_id}-2"
        assert _run_worker(api, tenant, doc_id) == "SUCCESS"
    assert api.get(f"/api/invoices/{doc_id}", headers=auth(tokens)).json()["error"] is None


def test_in_house_falls_back_to_gemini(api):
    tokens = signup(api, "fallback@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice"))
    with engines(FakeEngine("inhouse", raises=TimeoutError()), FakeEngine("gemini")):
        api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        _run_worker(api, _tenant(api, tokens), doc_id)
    data = api.get(f"/api/invoices/{doc_id}/fields", headers=auth(tokens)).json()
    assert data["engine"] == "gemini"
    assert [(a["engine"], a["outcome"]) for a in data["engine_attempts"]] == [("inhouse", "timeout"), ("gemini", "ok")]


def test_extract_without_engines_is_503(api):
    tokens = signup(api, "noengine@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice"))
    with engines():
        response = api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
    assert response.status_code == 503
    assert api.get(f"/api/invoices/{doc_id}", headers=auth(tokens)).json()["status"] == "uploaded"


def test_other_tenant_cannot_extract_or_read(api):
    owner = signup(api, "owner-x@example.com")
    other = signup(api, "other-x@example.com", org="Other Co")
    doc_id = _upload(api, owner, make_pdf("Tax Invoice"))
    with engines(FakeEngine("gemini")):
        assert api.post(f"/api/invoices/{doc_id}/extract", headers=auth(other)).status_code == 404
        assert api.get(f"/api/invoices/{doc_id}/fields", headers=auth(other)).status_code == 404
        # The worker never acts on another tenant's document either.
        assert _run_worker(api, _tenant(api, other), doc_id) is None


def test_delete_removes_extractions_but_keeps_usage(api):
    tokens = signup(api, "delete-x@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice"))
    with engines(FakeEngine("gemini")):
        api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        _run_worker(api, _tenant(api, tokens), doc_id)

    assert api.delete(f"/api/invoices/{doc_id}", headers=auth(tokens)).status_code == 204
    db = _db(api)
    assert api.portal.call(db.extractions.count_documents, {"document_id": doc_id}) == 0
    assert api.portal.call(db.usage_events.count_documents, {"document_id": doc_id}) == 1


@pytest.mark.parametrize("missing", ["doc_000000000000000000000000"])
def test_extract_unknown_document_is_404(api, missing):
    tokens = signup(api, "unknown-x@example.com")
    with engines(FakeEngine("gemini")):
        assert api.post(f"/api/invoices/{missing}/extract", headers=auth(tokens)).status_code == 404
