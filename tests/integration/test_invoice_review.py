"""Phase 4: templates, field corrections and export."""

from __future__ import annotations

import csv
import io
import json

from openpyxl import load_workbook

from src.extraction.api.routes import build_extraction_service
from tests.factories import make_pdf
from tests.fakes import FakeEngine, blocks
from tests.integration.conftest import auth, signup
from tests.integration.test_invoice_extraction import _tenant, _upload, engines


def _extracted(
    api, tokens, engine: FakeEngine | None = None, template_id: str | None = None, expect: str = "SUCCESS"
) -> str:
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice", f"{template_id}"))
    with engines(engine or FakeEngine("gemini")):
        body = {"template_id": template_id} if template_id else None
        response = api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens), json=body)
        assert response.status_code == 202, response.text
        service = build_extraction_service(api.app.state.resources)
        assert api.portal.call(service.run, _tenant(api, tokens), doc_id) == expect
    return doc_id


# --------------------------------------------------------------------------
# Templates
# --------------------------------------------------------------------------


def test_template_crud_and_validation(api):
    tokens = signup(api, "tpl@example.com")
    h = auth(tokens)

    created = api.post(
        "/api/templates",
        headers=h,
        json={
            "name": "Tally import",
            "excluded_pans": ["aaapl1234c", "29AABCU9603R1ZM"],
            "fields": ["invoice.invoice_number", "invoice.invoice_date", "gstin"],
            "line_item_fields": ["description", "quantity"],
            "labels": {"invoice.invoice_number": "Voucher No", "line_items.quantity": "Qty"},
            "is_default": True,
        },
    )
    assert created.status_code == 201, created.text
    tpl = created.json()
    assert tpl["id"].startswith("tpl_")
    assert tpl["excluded_pans"] == ["AAAPL1234C", "AABCU9603R"]  # GSTIN reduced to its PAN
    assert tpl["doc_type"] == "invoice" and tpl["is_default"] is True

    assert api.post("/api/templates", headers=h, json={"name": "tally IMPORT"}).status_code == 409
    bad_field = api.post("/api/templates", headers=h, json={"name": "Bad", "fields": ["invoice.nope"]})
    assert bad_field.status_code == 400
    assert bad_field.json()["error"]["details"]["unknown_fields"] == ["invoice.nope"]
    assert api.post("/api/templates", headers=h, json={"name": "Bad", "excluded_pans": ["123"]}).status_code == 422

    second = api.post("/api/templates", headers=h, json={"name": "Second", "is_default": True}).json()
    listed = api.get("/api/templates?doc_type=invoice", headers=h).json()["items"]
    assert {t["name"]: t["is_default"] for t in listed} == {"Tally import": False, "Second": True}

    patched = api.patch(f"/api/templates/{tpl['id']}", headers=h, json={"review_threshold": 0.9, "name": "Tally"})
    assert patched.status_code == 200
    assert patched.json()["review_threshold"] == 0.9
    assert patched.json()["fields"] == ["invoice.invoice_number", "invoice.invoice_date", "gstin"]  # untouched

    assert api.delete(f"/api/templates/{second['id']}", headers=h).status_code == 204
    assert api.get(f"/api/templates/{second['id']}", headers=h).status_code == 404

    other = signup(api, "tpl-other@example.com", org="Other Co")
    assert api.get(f"/api/templates/{tpl['id']}", headers=auth(other)).status_code == 404
    assert api.get("/api/templates", headers=auth(other)).json()["items"] == []


def test_template_is_applied_at_extract_time(api):
    tokens = signup(api, "tpl-apply@example.com")
    h = auth(tokens)
    default = api.post(
        "/api/templates", headers=h, json={"name": "Default", "excluded_pans": ["AAAPL1234C"], "is_default": True}
    ).json()
    named = api.post("/api/templates", headers=h, json={"name": "Named", "excluded_pans": ["AABCU9603R"]}).json()

    engine = FakeEngine("gemini")
    doc_id = _extracted(api, tokens, engine)
    assert engine.last_request.options == {"template_id": default["id"], "excluded_pans": ["AAAPL1234C"]}
    assert api.get(f"/api/invoices/{doc_id}", headers=h).json()["template_id"] == default["id"]

    engine = FakeEngine("gemini")
    _extracted(api, tokens, engine, template_id=named["id"])
    assert engine.last_request.options["excluded_pans"] == ["AABCU9603R"]

    doc = _upload(api, tokens, make_pdf("Tax Invoice", "unknown template"))
    with engines(FakeEngine("gemini")):
        missing = api.post(f"/api/invoices/{doc}/extract", headers=h, json={"template_id": "tpl_missing"})
    assert missing.status_code == 404
    assert api.get(f"/api/invoices/{doc}", headers=h).json()["status"] == "uploaded"


# --------------------------------------------------------------------------
# Corrections
# --------------------------------------------------------------------------


def test_correct_fields_keeps_original_and_audit_trail(api):
    tokens = signup(api, "review@example.com")
    h = auth(tokens)
    doc_id = _extracted(api, tokens)

    response = api.patch(
        f"/api/invoices/{doc_id}/fields",
        headers=h,
        json={
            "fields": {"invoice.invoice_number": "SE/25-26/1742", "invoice.invoice_total": "11900.50"},
            "line_items": [
                {"index": 0, "values": {"quantity": 12}},
                {"index": 1, "remove": True},
                {"values": {"description": "Freight", "amount": 250}},
            ],
            "revision": 0,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    number = data["fields"]["invoice.invoice_number"]
    assert number["value"] == "SE/25-26/1742"
    assert number["source"] == "user" and number["confidence"] == 1.0
    assert number["original"] == {"value": "SE/25-26/1741", "confidence": 0.85, "source": "model"}
    assert data["fields"]["invoice.invoice_total"]["value"] == 11900.5  # validated and coerced
    assert data["result"]["invoice"]["invoice_number"] == "SE/25-26/1742"
    assert data["fields"]["supplier.name"]["source"] == "model"  # untouched

    rows = data["line_items"]
    assert len(rows) == 2
    assert rows[0]["quantity"]["value"] == 12 and rows[0]["quantity"]["original"]["value"] == 10
    assert rows[0]["description"]["source"] == "model"
    assert rows[1]["description"] == {"value": "Freight", "confidence": 1.0, "source": "user", "original": None}

    assert data["revision"] == 1
    changes = data["corrections"][0]["changes"]
    assert {c["path"] for c in changes} >= {"invoice.invoice_number", "line_items.1", "line_items.0.quantity"}
    assert data["corrections"][0]["by"].startswith("usr_")

    assert api.get(f"/api/invoices/{doc_id}", headers=h).json()["status"] == "reviewed"

    # A second correction keeps the engine's value as the original, not the first correction.
    again = api.patch(f"/api/invoices/{doc_id}/fields", headers=h, json={"fields": {"invoice.invoice_number": "X-1"}})
    assert again.json()["fields"]["invoice.invoice_number"]["original"]["value"] == "SE/25-26/1741"
    assert again.json()["revision"] == 2


def test_correction_errors(api):
    tokens = signup(api, "review-errors@example.com")
    h = auth(tokens)
    doc_id = _extracted(api, tokens)
    url = f"/api/invoices/{doc_id}/fields"

    assert api.patch(url, headers=h, json={}).status_code == 400
    unknown = api.patch(url, headers=h, json={"fields": {"invoice.nope": 1}})
    assert unknown.status_code == 400 and unknown.json()["error"]["details"]["unknown_fields"] == ["invoice.nope"]
    wrong_type = api.patch(url, headers=h, json={"fields": {"invoice.invoice_total": "a lot"}})
    assert wrong_type.status_code == 422
    assert api.patch(url, headers=h, json={"line_items": [{"index": 9, "values": {"quantity": 1}}]}).status_code == 400

    api.patch(url, headers=h, json={"fields": {"po_number": "PO-1"}})
    stale = api.patch(url, headers=h, json={"fields": {"po_number": "PO-2"}, "revision": 0})
    assert stale.status_code == 409 and stale.json()["error"]["details"]["revision"] == 1

    # A section the engine could not read can be filled in by hand.
    no_fs = _extracted(
        api, tokens, FakeEngine("gemini", output_blocks=blocks(fs=None), errors={"fs": "x"}), expect="PARTIAL_SUCCESS"
    )
    filled = api.patch(f"/api/invoices/{no_fs}/fields", headers=h, json={"fields": {"supplier.name": "Acme Pvt Ltd"}})
    assert filled.status_code == 200
    assert filled.json()["result"]["supplier"]["name"] == "Acme Pvt Ltd"

    other = signup(api, "review-other@example.com", org="Other Co")
    assert api.patch(url, headers=auth(other), json={"fields": {"po_number": "x"}}).status_code == 404


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------


def test_export_formats_follow_the_template(api):
    tokens = signup(api, "export@example.com")
    h = auth(tokens)
    api.post(
        "/api/templates",
        headers=h,
        json={
            "name": "Export",
            "is_default": True,
            "fields": ["invoice.invoice_number", "invoice.invoice_total", "supplier.gstin", "po_number"],
            "line_item_fields": ["description", "quantity"],
            "labels": {"invoice.invoice_number": "Voucher No", "line_items.quantity": "Qty"},
            "review_threshold": 0.9,
        },
    )
    doc_id = _extracted(api, tokens)
    api.patch(f"/api/invoices/{doc_id}/fields", headers=h, json={"fields": {"po_number": "=HYPERLINK(1)"}})

    exported = api.get(f"/api/invoices/{doc_id}/export?format=json", headers=h)
    assert exported.status_code == 200
    assert exported.headers["content-disposition"] == 'attachment; filename="invoice-extraction.json"'
    body = json.loads(exported.content)
    assert list(body["fields"]) == ["invoice.invoice_number", "invoice.invoice_total", "supplier.gstin", "po_number"]
    assert body["fields"]["invoice.invoice_total"] == 11800
    assert body["line_items"][0] == {"description": "SUPREME KRAFT | NATURAL | 140 GSM", "quantity": 10}
    assert "invoice.invoice_number" in body["needs_review"]  # 0.85 < 0.9
    assert "po_number" not in body["needs_review"]  # corrected by a person
    assert body["extraction"]["revision"] == 1

    as_csv = api.get(f"/api/invoices/{doc_id}/export?format=csv", headers=h)
    assert as_csv.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(as_csv.content.decode("utf-8-sig"))))
    assert rows[0] == [
        "Voucher No",
        "invoice.invoice_total",
        "supplier.gstin",
        "po_number",
        "line_items.description",
        "Qty",
    ]
    assert len(rows) == 3  # header + one row per line item
    assert rows[1][3] == "'=HYPERLINK(1)"  # not a live formula

    as_xlsx = api.get(f"/api/invoices/{doc_id}/export?format=xlsx", headers=h)
    workbook = load_workbook(io.BytesIO(as_xlsx.content))
    fields = workbook["Fields"]
    assert [c.value for c in fields[1]] == ["Field", "Label", "Value", "Confidence", "Source"]
    assert fields["C2"].value == "SE/25-26/1741" and fields["D2"].value == 0.85
    assert fields["A2"].fill.start_color.rgb.endswith("FFF4CE")  # flagged for review
    assert fields["C5"].value == "'=HYPERLINK(1)" and fields["C5"].data_type == "s"
    assert workbook["Line items"].max_row == 3

    assert api.get(f"/api/invoices/{doc_id}/export?format=pdf", headers=h).status_code == 422


def test_export_before_extraction_is_409(api):
    tokens = signup(api, "export-early@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice", "early"))
    assert api.get(f"/api/invoices/{doc_id}/export", headers=auth(tokens)).status_code == 409
