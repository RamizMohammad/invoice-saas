from __future__ import annotations

from src.common.config.settings import UploadSettings
from tests.factories import make_pdf, make_png
from tests.integration.conftest import auth, signup


def _upload(api, tokens, data: bytes, filename: str = "invoice.pdf", content_type: str = "application/pdf"):
    return api.post("/api/invoices/upload", headers=auth(tokens), files={"file": (filename, data, content_type)})


def _storage(api):
    return api.app.state.resources.storage


def test_upload_pdf_and_image(api):
    tokens = signup(api, "upload@example.com")

    pdf = _upload(api, tokens, make_pdf("Tax Invoice", "Invoice No: INV-1", pages=3))
    assert pdf.status_code == 201, pdf.text
    body = pdf.json()
    assert body["id"].startswith("doc_")
    assert body["doc_type"] == "invoice"
    assert body["status"] == "uploaded"
    assert body["content_type"] == "application/pdf"
    assert body["page_count"] == 3
    assert body["source"] == "dashboard"
    assert body["is_duplicate"] is False

    image = _upload(api, tokens, make_png(), filename="scan.png", content_type="image/png")
    assert image.status_code == 201
    assert image.json()["content_type"] == "image/png"
    assert image.json()["page_count"] == 1


def test_identical_upload_returns_the_existing_document(api):
    tokens = signup(api, "dedup@example.com")
    data = make_pdf("Invoice No: DUP-1")
    first = _upload(api, tokens, data).json()

    second = _upload(api, tokens, data, filename="renamed.pdf")
    assert second.status_code == 200
    assert second.json()["id"] == first["id"]
    assert second.json()["is_duplicate"] is True

    # Another tenant uploading the same bytes gets its own document.
    other = signup(api, "dedup-other@example.com")
    assert _upload(api, other, data).status_code == 201


def test_type_is_sniffed_from_bytes_not_extension(api):
    tokens = signup(api, "sniff@example.com")
    fake = _upload(api, tokens, b"#!/bin/sh\necho not a pdf\n" * 10, filename="invoice.pdf")
    assert fake.status_code == 415
    assert fake.json()["error"]["code"] == "unsupported_file_type"

    # A real PDF with a misleading extension is accepted as a PDF.
    real = _upload(api, tokens, make_pdf("x"), filename="invoice.txt", content_type="text/plain")
    assert real.status_code == 201
    assert real.json()["content_type"] == "application/pdf"


def test_bad_files_are_rejected(make_api):
    api = make_api(upload=UploadSettings(max_file_size_mb=1, max_pages=2))
    tokens = signup(api, "limits@example.com")

    assert _upload(api, tokens, b"").status_code == 400
    assert _upload(api, tokens, make_pdf(pages=3)).status_code == 413
    assert _upload(api, tokens, b"%PDF-1.7\n" + b"\x00" * (1024 * 1024 + 10)).status_code == 413
    broken = _upload(api, tokens, b"%PDF-1.7\nthis is not really a pdf body")
    assert broken.status_code == 400


def test_filename_is_reduced_to_a_safe_display_name(api):
    tokens = signup(api, "names@example.com")
    body = _upload(api, tokens, make_pdf("names"), filename="../../etc/passwd.pdf").json()
    assert body["filename"] == "passwd.pdf"


def test_list_is_paginated_newest_first_and_filterable(api):
    tokens = signup(api, "list@example.com")
    ids = [_upload(api, tokens, make_pdf(f"Invoice {n}")).json()["id"] for n in range(3)]

    page_one = api.get("/api/invoices?limit=2", headers=auth(tokens)).json()
    assert [item["id"] for item in page_one["items"]] == [ids[2], ids[1]]
    assert page_one["next_cursor"] == ids[1]

    page_two = api.get(f"/api/invoices?limit=2&cursor={page_one['next_cursor']}", headers=auth(tokens)).json()
    assert [item["id"] for item in page_two["items"]] == [ids[0]]
    assert page_two["next_cursor"] is None

    assert len(api.get("/api/invoices?status=uploaded", headers=auth(tokens)).json()["items"]) == 3
    assert api.get("/api/invoices?status=extracted", headers=auth(tokens)).json()["items"] == []
    assert api.get("/api/invoices?status=bogus", headers=auth(tokens)).status_code == 422
    assert api.get("/api/invoices?cursor=nope", headers=auth(tokens)).status_code == 400


def test_documents_are_invisible_across_tenants(api):
    owner = signup(api, "doc-owner@example.com")
    intruder = signup(api, "doc-intruder@example.com")
    document_id = _upload(api, owner, make_pdf("private")).json()["id"]

    assert api.get(f"/api/invoices/{document_id}", headers=auth(intruder)).status_code == 404
    assert api.delete(f"/api/invoices/{document_id}", headers=auth(intruder)).status_code == 404
    assert api.get("/api/invoices", headers=auth(intruder)).json()["items"] == []
    assert api.get(f"/api/invoices/{document_id}", headers=auth(owner)).status_code == 200


def test_delete_removes_record_and_files(api):
    tokens = signup(api, "delete@example.com")
    data = make_pdf("to delete")
    document = _upload(api, tokens, data).json()
    tenant_id = api.get("/api/me", headers=auth(tokens)).json()["tenant"]["id"]
    key = f"tenants/{tenant_id}/documents/{document['id']}/original.pdf"
    assert api.portal.call(_storage(api).exists, key)

    assert api.delete(f"/api/invoices/{document['id']}", headers=auth(tokens)).status_code == 204
    assert api.get(f"/api/invoices/{document['id']}", headers=auth(tokens)).status_code == 404
    assert not api.portal.call(_storage(api).exists, key)
    assert api.delete(f"/api/invoices/{document['id']}", headers=auth(tokens)).status_code == 404

    # The same file can be uploaded again as a new document.
    again = _upload(api, tokens, data)
    assert again.status_code == 201
    assert again.json()["id"] != document["id"]


def test_intake_requires_a_user_token(api):
    assert api.get("/api/invoices").status_code == 401
    assert api.post("/api/invoices/upload", files={"file": ("a.pdf", make_pdf(), "application/pdf")}).status_code == 401
