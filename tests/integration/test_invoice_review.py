"""Phase 4: field corrections and export."""

from __future__ import annotations

import csv
import io
import json
import uuid

from openpyxl import load_workbook

from src.document_types import load_document_types
from src.engine.extraction.api.routes import build_extraction_service
from src.engine.extraction.registry import get_result_schema
from tests.factories import make_pdf
from tests.fakes import FakeEngine, blocks
from tests.integration.conftest import auth, signup
from tests.integration.test_invoice_extraction import _tenant, _upload, engines


def _extracted(api, tokens, engine: FakeEngine | None = None, expect: str = "SUCCESS") -> str:
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice", uuid.uuid4().hex))
    with engines(engine or FakeEngine("gemini")):
        response = api.post(f"/api/invoices/{doc_id}/extract", headers=auth(tokens))
        assert response.status_code == 202, response.text
        service = build_extraction_service(api.app.state.resources)
        assert api.portal.call(service.run, _tenant(api, tokens), doc_id) == expect
    return doc_id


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


def test_export_formats(api):
    tokens = signup(api, "export@example.com")
    h = auth(tokens)
    load_document_types()
    schema = get_result_schema("invoice")
    paths = schema.field_paths()
    item_names = schema.line_item_fields()
    doc_id = _extracted(api, tokens)
    api.patch(f"/api/invoices/{doc_id}/fields", headers=h, json={"fields": {"po_number": "=HYPERLINK(1)"}})

    exported = api.get(f"/api/invoices/{doc_id}/export?format=json", headers=h)
    assert exported.status_code == 200
    assert exported.headers["content-disposition"] == 'attachment; filename="invoice-extraction.json"'
    body = json.loads(exported.content)
    assert list(body["fields"]) == paths  # every field, in schema order
    assert body["fields"]["invoice.invoice_total"] == 11800
    assert body["line_items"][0]["description"] == "SUPREME KRAFT | NATURAL | 140 GSM"
    assert body["line_items"][0]["quantity"] == 10
    assert "po_number" not in body["needs_review"]  # corrected by a person
    assert body["extraction"]["revision"] == 1

    as_csv = api.get(f"/api/invoices/{doc_id}/export?format=csv", headers=h)
    assert as_csv.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(as_csv.content.decode("utf-8-sig"))))
    assert rows[0] == paths + [f"line_items.{name}" for name in item_names]
    assert len(rows) == 3  # header + one row per line item
    assert rows[1][paths.index("po_number")] == "'=HYPERLINK(1)"  # not a live formula

    as_xlsx = api.get(f"/api/invoices/{doc_id}/export?format=xlsx", headers=h)
    workbook = load_workbook(io.BytesIO(as_xlsx.content))
    fields = workbook["Fields"]
    assert [c.value for c in fields[1]] == ["Field", "Label", "Value", "Confidence", "Source"]
    by_path = {row[0].value: row for row in fields.iter_rows(min_row=2)}
    assert by_path["invoice.invoice_number"][2].value == "SE/25-26/1741"
    assert by_path["invoice.invoice_number"][3].value == 0.85
    assert by_path["po_number"][2].value == "'=HYPERLINK(1)" and by_path["po_number"][2].data_type == "s"
    assert workbook["Line items"].max_row == 3

    assert api.get(f"/api/invoices/{doc_id}/export?format=pdf", headers=h).status_code == 422


def test_export_before_extraction_is_409(api):
    tokens = signup(api, "export-early@example.com")
    doc_id = _upload(api, tokens, make_pdf("Tax Invoice", "early"))
    assert api.get(f"/api/invoices/{doc_id}/export", headers=auth(tokens)).status_code == 409
