"""The extraction loop: queue, worker run, poll, failure and retry, engine fallback."""

from __future__ import annotations

from arq.jobs import Job

from src.extraction.engines.base import EngineError
from tests.factories import make_einvoice_qr_png, make_pdf, make_pdf_with_image
from tests.fakes import FakeEngine
from tests.integration.conftest import create, db, engines, run_worker


def test_upload_queue_run_and_poll(api):
    with engines(FakeEngine("gemini")):
        created = create(api, make_pdf_with_image(make_einvoice_qr_png(), "Tax Invoice"))
        assert created.status_code == 202, created.text
        doc_id = created.json()["id"]
        assert created.json()["status"] == "queued"

        # The job is really on the arq queue.
        queue = api.app.state.resources.queue
        assert api.portal.call(queue.pool.exists, f"arq:job:extract-{doc_id}-1") == 1

        not_ready = api.get(f"/v1/extractions/{doc_id}/export")
        assert not_ready.status_code == 409

        assert run_worker(api, doc_id) == "SUCCESS"

    done = api.get(f"/v1/extractions/{doc_id}").json()
    assert done["status"] == "completed"
    result = done["result"]
    assert result["status"] == "SUCCESS"
    assert result["engine"] == "gemini"
    assert result["extraction_id"].startswith("ext_")
    assert result["fields"]["invoice.invoice_number"] == {
        "value": "INV/QR/001",
        "confidence": 0.99,
        "source": "qr",
        "original": None,
    }
    assert result["fields"]["supplier.name"]["confidence"] == 0.85
    assert result["line_items"][0]["description"]["value"].startswith("SUPREME KRAFT")
    assert result["revision"] == 0 and result["reviewed"] is False

    record = api.portal.call(db(api).extractions.find_one, {"document_id": doc_id})
    assert record["engine_attempts"][0]["outcome"] == "ok"
    assert record["usage"]["pages"] == 1
    assert "tenant_id" not in record
    # No usage or billing collections any more.
    assert "usage_events" not in api.portal.call(db(api).list_collection_names)


def test_failed_extraction_and_retry_by_uploading_again(api):
    data = make_pdf("Tax Invoice", "Invoice No: F-1")
    with engines(FakeEngine("gemini", raises=EngineError("gemini_quota_exceeded", "Gemini API quota exceeded."))):
        doc_id = create(api, data).json()["id"]
        assert run_worker(api, doc_id) == "ERROR"

    failed = api.get(f"/v1/extractions/{doc_id}").json()
    assert failed["status"] == "failed" and failed["result"] is None
    assert failed["error"]["code"] == "gemini_quota_exceeded"
    export = api.get(f"/v1/extractions/{doc_id}/export")
    assert export.status_code == 409
    assert export.json()["error"]["details"]["error_code"] == "gemini_quota_exceeded"
    record = api.portal.call(db(api).extractions.find_one, {"document_id": doc_id})
    assert record["status"] == "ERROR" and record["error"]["code"] == "gemini_quota_exceeded"

    # The same file again re-queues the failed document instead of making a new one.
    with engines(FakeEngine("gemini")):
        retry = create(api, data)
        assert retry.status_code == 202 and retry.json()["id"] == doc_id
        queue = api.app.state.resources.queue
        assert api.portal.call(queue.pool.exists, f"arq:job:extract-{doc_id}-2") == 1
        assert run_worker(api, doc_id) == "SUCCESS"
    done = api.get(f"/v1/extractions/{doc_id}").json()
    assert done["status"] == "completed" and done["error"] is None


def test_duplicate_of_a_completed_document_is_not_extracted_again(api):
    data = make_pdf("Tax Invoice", "once")
    engine = FakeEngine("gemini")
    with engines(engine):
        doc_id = create(api, data).json()["id"]
        run_worker(api, doc_id)
        again = create(api, data)
    assert again.status_code == 200 and again.json()["status"] == "completed"
    assert engine.calls == 1


def test_in_house_falls_back_to_gemini(api):
    with engines(FakeEngine("inhouse", raises=TimeoutError()), FakeEngine("gemini")):
        doc_id = create(api, make_pdf("Tax Invoice")).json()["id"]
        run_worker(api, doc_id)
    assert api.get(f"/v1/extractions/{doc_id}").json()["result"]["engine"] == "gemini"
    record = api.portal.call(db(api).extractions.find_one, {"document_id": doc_id})
    assert [(a["engine"], a["outcome"]) for a in record["engine_attempts"]] == [
        ("inhouse", "timeout"),
        ("gemini", "ok"),
    ]


def test_upload_without_engines_is_503(api):
    with engines():
        response = create(api, make_pdf("Tax Invoice"))
    assert response.status_code == 503
    (document,) = api.portal.call(lambda: db(api).documents.find({}).to_list())
    assert document["status"] == "uploaded"


def test_worker_skips_unknown_or_deleted_documents(api):
    assert run_worker(api, "doc_000000000000000000000000") is None
    with engines(FakeEngine("gemini")):
        doc_id = create(api, make_pdf("Tax Invoice", "gone")).json()["id"]
        api.delete(f"/v1/extractions/{doc_id}")
        assert run_worker(api, doc_id) is None


def test_delete_removes_extractions(api):
    with engines(FakeEngine("gemini")):
        doc_id = create(api, make_pdf("Tax Invoice")).json()["id"]
        run_worker(api, doc_id)
    assert api.delete(f"/v1/extractions/{doc_id}").status_code == 204
    assert api.portal.call(db(api).extractions.count_documents, {"document_id": doc_id}) == 0


def test_job_carries_the_request_trace_id(api):
    with engines(FakeEngine("gemini")):
        doc_id = create(api, make_pdf("Tax Invoice"), headers={"X-Request-ID": "trace-test-0001"}).json()["id"]
    job = Job(f"extract-{doc_id}-1", api.app.state.resources.queue.pool)
    info = api.portal.call(job.info)
    assert info.args == (doc_id,)
    assert info.kwargs == {"trace_id": "trace-test-0001"}
