"""Uploads through POST /v1/extractions: file checks, dedup, listing and delete."""

from __future__ import annotations

import pytest

from src.common.config.settings import UploadSettings
from tests.factories import make_pdf, make_png
from tests.fakes import FakeEngine
from tests.integration.conftest import count, create, engines, row


@pytest.fixture(autouse=True)
def _gemini():
    with engines(FakeEngine("gemini")):
        yield


def test_upload_pdf_and_image(api):
    pdf = create(api, make_pdf("Tax Invoice", "Invoice No: INV-1", pages=3))
    assert pdf.status_code == 202, pdf.text
    body = pdf.json()
    assert body["id"].startswith("doc_")
    assert body["object"] == "extraction"
    assert body["doc_type"] == "invoice"
    assert body["status"] == "queued"
    assert body["file"] == {
        "filename": "invoice.pdf",
        "content_type": "application/pdf",
        "size_bytes": body["file"]["size_bytes"],
        "page_count": 3,
    }
    assert body["result"] is None and body["error"] is None

    image = create(api, make_png(), filename="scan.png", content_type="image/png")
    assert image.status_code == 202
    assert image.json()["file"]["content_type"] == "image/png"
    assert image.json()["file"]["page_count"] == 1

    # The file is stored under documents/<id>/, with no tenant in the path.
    record = row(api, "documents", id=body["id"])
    assert record["storage_key"] == f"documents/{body['id']}/original.pdf"
    assert "tenant_id" not in record


def test_identical_upload_returns_the_existing_document(api):
    data = make_pdf("Invoice No: DUP-1")
    first = create(api, data).json()

    second = create(api, data, filename="renamed.pdf")
    assert second.status_code == 200
    assert second.json()["id"] == first["id"]
    assert count(api, "documents") == 1


def test_dedupe_false_always_creates_a_new_extraction(api):
    data = make_pdf("Invoice No: OWN-1")
    shared = create(api, data).json()["id"]

    first = create(api, data, dedupe=False)
    second = create(api, data, dedupe=False)
    assert first.status_code == second.status_code == 202
    ids = {shared, first.json()["id"], second.json()["id"]}
    assert len(ids) == 3
    # A normal upload still finds the one deduplicated copy, never a private one.
    assert create(api, data).json()["id"] == shared


def test_list_by_ids(api):
    a, _, c = (create(api, make_pdf(f"Invoice No: IDS-{n}")).json()["id"] for n in range(3))
    listed = api.get("/v1/extractions", params={"ids": f"{a},{c},doc_missing"}).json()["items"]
    assert [item["id"] for item in listed] == [c, a]
    assert api.get("/v1/extractions", params={"ids": ",".join(["doc_x"] * 101)}).status_code == 400


def test_type_is_sniffed_from_bytes_not_extension(api):
    fake = create(api, b"#!/bin/sh\necho not a pdf\n" * 10, filename="invoice.pdf")
    assert fake.status_code == 415
    assert fake.json()["error"]["code"] == "unsupported_file_type"

    # A real PDF with a misleading extension is accepted as a PDF.
    real = create(api, make_pdf("x"), filename="invoice.txt", content_type="text/plain")
    assert real.status_code == 202
    assert real.json()["file"]["content_type"] == "application/pdf"


def test_bad_files_are_rejected(make_api):
    api = make_api(upload=UploadSettings(max_file_size_mb=1, max_pages=2))
    assert create(api, b"").status_code == 400
    assert create(api, make_pdf(pages=3)).status_code == 413
    assert create(api, b"%PDF-1.7\n" + b"\x00" * (1024 * 1024 + 10)).status_code == 413
    assert create(api, b"%PDF-1.7\nthis is not really a pdf body").status_code == 400


def test_unknown_doc_type_is_400(api):
    response = create(api, make_pdf("x"), doc_type="nope")
    assert response.status_code == 400
    assert response.json()["error"]["details"]["supported"] == ["bank_statement", "invoice", "payment_advice"]


def test_filename_is_reduced_to_a_safe_display_name(api):
    body = create(api, make_pdf("names"), filename="../../etc/passwd.pdf").json()
    assert body["file"]["filename"] == "passwd.pdf"


def test_list_is_paginated_newest_first_and_filterable(api):
    ids = [create(api, make_pdf(f"Invoice {n}")).json()["id"] for n in range(3)]

    page_one = api.get("/v1/extractions?limit=2").json()
    assert [item["id"] for item in page_one["items"]] == [ids[2], ids[1]]
    assert page_one["next_cursor"] == ids[1]

    page_two = api.get(f"/v1/extractions?limit=2&cursor={page_one['next_cursor']}").json()
    assert [item["id"] for item in page_two["items"]] == [ids[0]]
    assert page_two["next_cursor"] is None

    assert len(api.get("/v1/extractions?status=queued").json()["items"]) == 3
    assert api.get("/v1/extractions?status=completed").json()["items"] == []
    assert len(api.get("/v1/extractions?doc_type=invoice").json()["items"]) == 3
    assert api.get("/v1/extractions?doc_type=bank_statement").json()["items"] == []
    assert api.get("/v1/extractions?status=bogus").status_code == 422
    assert api.get("/v1/extractions?doc_type=nope").status_code == 400
    assert api.get("/v1/extractions?cursor=nope").status_code == 400


def test_delete_removes_record_and_files(api):
    data = make_pdf("to delete")
    document = create(api, data).json()
    storage = api.app.state.resources.storage
    key = f"documents/{document['id']}/original.pdf"
    assert api.portal.call(storage.exists, key)

    assert api.delete(f"/v1/extractions/{document['id']}").status_code == 204
    assert api.get(f"/v1/extractions/{document['id']}").status_code == 404
    assert not api.portal.call(storage.exists, key)
    assert api.delete(f"/v1/extractions/{document['id']}").status_code == 404

    # The same file can be uploaded again as a new document.
    again = create(api, data)
    assert again.status_code == 202
    assert again.json()["id"] != document["id"]


def test_unknown_id_is_404(api):
    missing = "doc_000000000000000000000000"
    assert api.get(f"/v1/extractions/{missing}").status_code == 404
    assert api.get(f"/v1/extractions/{missing}/export").status_code == 404
    assert api.patch(f"/v1/extractions/{missing}/fields", json={"fields": {"po_number": "x"}}).status_code == 404
