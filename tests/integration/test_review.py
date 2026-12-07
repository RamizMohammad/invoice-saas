"""Field corrections and export."""

from __future__ import annotations

import csv
import io
import json
import uuid

from openpyxl import load_workbook

from src.extraction.doc_types import get_result_schema
from tests.factories import make_pdf
from tests.fakes import FakeEngine, blocks
from tests.integration.conftest import create, engines, row, run_worker


def _extracted(api, engine: FakeEngine | None = None, expect: str = "SUCCESS") -> str:
    with engines(engine or FakeEngine("gemini")):
        doc_id = create(api, make_pdf("Tax Invoice", uuid.uuid4().hex)).json()["id"]
        assert run_worker(api, doc_id) == expect
    return doc_id


def _record(api, doc_id: str) -> dict:
    return row(api, "extractions", document_id=doc_id)


def test_correct_fields_keeps_original_and_audit_trail(api):
    doc_id = _extracted(api)
    response = api.patch(
        f"/v1/extractions/{doc_id}/fields",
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
    body = response.json()
    assert body["status"] == "completed"
    result = body["result"]
    number = result["fields"]["invoice.invoice_number"]
    assert number["value"] == "SE/25-26/1742"
    assert number["source"] == "user" and number["confidence"] == 1.0
    assert number["original"] == {"value": "SE/25-26/1741", "confidence": 0.85, "source": "model"}
    assert result["fields"]["invoice.invoice_total"]["value"] == 11900.5  # validated and coerced
    assert result["fields"]["supplier.name"]["source"] == "model"  # untouched

    rows = result["line_items"]
    assert len(rows) == 2
    assert rows[0]["quantity"]["value"] == 12 and rows[0]["quantity"]["original"]["value"] == 10
    assert rows[0]["description"]["source"] == "model"
    assert rows[1]["description"] == {"value": "Freight", "confidence": 1.0, "source": "user", "original": None}
    assert result["revision"] == 1 and result["reviewed"] is True

    record = _record(api, doc_id)
    assert record["result"]["invoice"]["invoice_number"] == "SE/25-26/1742"
    # The stored master format follows the correction, with derived values and checks re-run.
    master = record["master"]
    assert master["invoice"]["invoice_number"] == "SE/25-26/1742"
    assert master["invoice"]["invoice_total"] == 11900.5
    assert [r["description"] for r in master["line_items"]][1] == "Freight"
    assert master["supplier"]["state"] == "Maharashtra" and master["checks"]
    changes = record["corrections"][0]["changes"]
    assert {c["path"] for c in changes} >= {"invoice.invoice_number", "line_items.1", "line_items.0.quantity"}
    assert row(api, "documents", id=doc_id)["status"] == "reviewed"

    # A second correction keeps the engine's value as the original, not the first correction.
    again = api.patch(f"/v1/extractions/{doc_id}/fields", json={"fields": {"invoice.invoice_number": "X-1"}})
    assert again.json()["result"]["fields"]["invoice.invoice_number"]["original"]["value"] == "SE/25-26/1741"
    assert again.json()["result"]["revision"] == 2


def test_correction_errors(api):
    doc_id = _extracted(api)
    url = f"/v1/extractions/{doc_id}/fields"

    assert api.patch(url, json={}).status_code == 400
    unknown = api.patch(url, json={"fields": {"invoice.nope": 1}})
    assert unknown.status_code == 400 and unknown.json()["error"]["details"]["unknown_fields"] == ["invoice.nope"]
    assert api.patch(url, json={"fields": {"invoice.invoice_total": "a lot"}}).status_code == 422
    assert api.patch(url, json={"line_items": [{"index": 9, "values": {"quantity": 1}}]}).status_code == 400

    api.patch(url, json={"fields": {"po_number": "PO-1"}})
    stale = api.patch(url, json={"fields": {"po_number": "PO-2"}, "revision": 0})
    assert stale.status_code == 409 and stale.json()["error"]["details"]["revision"] == 1

    # A section the engine could not read can be filled in by hand.
    no_fs = _extracted(
        api, FakeEngine("gemini", output_blocks=blocks(fs=None), errors={"fs": "x"}), expect="PARTIAL_SUCCESS"
    )
    filled = api.patch(f"/v1/extractions/{no_fs}/fields", json={"fields": {"supplier.name": "Acme Pvt Ltd"}})
    assert filled.status_code == 200
    assert _record(api, no_fs)["result"]["supplier"]["name"] == "Acme Pvt Ltd"


def test_export_formats(api):
    schema = get_result_schema("invoice")
    paths = schema.field_paths()
    item_names = schema.line_item_fields()
    doc_id = _extracted(api)
    api.patch(f"/v1/extractions/{doc_id}/fields", json={"fields": {"po_number": "=HYPERLINK(1)"}})

    exported = api.get(f"/v1/extractions/{doc_id}/export?format=json")
    assert exported.status_code == 200
    assert exported.headers["content-disposition"] == 'attachment; filename="invoice-extraction.json"'
    body = json.loads(exported.content)
    assert list(body["fields"]) == paths  # every field, in schema order
    assert body["fields"]["invoice.invoice_total"] == 11800
    assert body["line_items"][0]["description"] == "SUPREME KRAFT | NATURAL | 140 GSM"
    assert body["line_items"][0]["quantity"] == 10
    assert "po_number" not in body["needs_review"]  # corrected by a person
    assert body["extraction"]["revision"] == 1

    as_csv = api.get(f"/v1/extractions/{doc_id}/export?format=csv")
    assert as_csv.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(as_csv.content.decode("utf-8-sig"))))
    assert rows[0] == paths + [f"line_items.{name}" for name in item_names]
    assert len(rows) == 3  # header + one row per line item
    assert rows[1][paths.index("po_number")] == "'=HYPERLINK(1)"  # not a live formula

    as_xlsx = api.get(f"/v1/extractions/{doc_id}/export?format=xlsx")
    workbook = load_workbook(io.BytesIO(as_xlsx.content))
    fields = workbook["Fields"]
    assert [c.value for c in fields[1]] == ["Field", "Label", "Value", "Confidence", "Source"]
    by_path = {row[0].value: row for row in fields.iter_rows(min_row=2)}
    assert by_path["invoice.invoice_number"][2].value == "SE/25-26/1741"
    assert by_path["invoice.invoice_number"][3].value == 0.85
    assert by_path["po_number"][2].value == "'=HYPERLINK(1)" and by_path["po_number"][2].data_type == "s"
    assert workbook["Line items"].max_row == 3

    assert api.get(f"/v1/extractions/{doc_id}/export?format=pdf").status_code == 422
