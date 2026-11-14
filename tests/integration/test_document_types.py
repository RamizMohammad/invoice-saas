"""Phase 7 done-when: adding a new type is one new package with no edits to the routes."""

from __future__ import annotations

import copy
from contextlib import contextmanager

from pydantic import BaseModel

from src.bank_statement.checks import check_balances
from src.extraction.engines.router import EngineRouter, EngineSlot
from src.extraction.generic.extractor import SchemaExtractor
from src.extraction.registry import _TYPES, DocumentTypeSpec, ResultSchema, override_extractor, register_document_type
from tests.factories import STATEMENT_ROWS, make_pdf, make_xlsx
from tests.fakes import FakeEngine
from tests.integration.conftest import auth, signup
from tests.integration.test_invoice_extraction import _run_worker, _tenant
from tests.statement_fixtures import STATEMENT_BLOCK

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@contextmanager
def statement_engine():
    from src.bank_statement.models import BankStatementExtraction

    extractor = SchemaExtractor(
        doc_type="bank_statement",
        router=EngineRouter(
            [EngineSlot(FakeEngine("gemini", output_blocks={"bank_statement": copy.deepcopy(STATEMENT_BLOCK)}), 5)]
        ),
        result_model=BankStatementExtraction,
        line_items_key="transactions",
        default_confidence=0.85,
        hook=check_balances,
    )
    with override_extractor("bank_statement", extractor):
        yield


def test_bank_statement_from_excel(api):
    tokens = signup(api, "bank@example.com")
    upload = api.post(
        "/api/bankdoc/upload",
        headers=auth(tokens),
        files={"file": ("statement.xlsx", make_xlsx(STATEMENT_ROWS), "application/octet-stream")},
    )
    assert upload.status_code == 201, upload.text
    body = upload.json()
    assert body["doc_type"] == "bank_statement" and body["content_type"] == XLSX_MIME and body["page_count"] == 1
    doc_id = body["id"]

    with statement_engine():
        assert api.post(f"/api/bankdoc/{doc_id}/extract", headers=auth(tokens)).status_code == 202
        assert _run_worker(api, _tenant(api, tokens), doc_id) == "SUCCESS"

    fields = api.get(f"/api/bankdoc/{doc_id}/fields", headers=auth(tokens)).json()
    assert fields["fields"]["closing_balance"]["value"] == 13000.0
    assert fields["line_items"][1]["debit"]["value"] == 2000.0
    assert fields["warnings"] == []

    # Corrections and export work on the type's own line items ("transactions").
    patched = api.patch(
        f"/api/bankdoc/{doc_id}/fields",
        json={"line_items": [{"index": 0, "values": {"reference": "UTR001-A"}}]},
        headers=auth(tokens),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["result"]["transactions"][0]["reference"] == "UTR001-A"
    csv_export = api.get(f"/api/bankdoc/{doc_id}/export?format=csv", headers=auth(tokens)).text
    assert "UTR001-A" in csv_export and "line_items.debit" in csv_export

    # The invoice routes do not see bank documents, and invoices refuse spreadsheets.
    assert api.get(f"/api/invoices/{doc_id}", headers=auth(tokens)).status_code == 404
    refused = api.post(
        "/api/invoices/upload",
        headers=auth(tokens),
        files={"file": ("s.xlsx", make_xlsx(STATEMENT_ROWS), XLSX_MIME)},
    )
    assert refused.status_code == 415 and "Excel" not in refused.json()["error"]["message"]


def test_doc_types_route_and_templates(api):
    tokens = signup(api, "types@example.com")
    items = {t["name"]: t for t in api.get("/api/doc-types", headers=auth(tokens)).json()["items"]}
    assert set(items) == {"invoice", "bank_statement", "payment_advice"}
    assert items["bank_statement"]["path"] == "/api/bankdoc"
    assert items["bank_statement"]["line_items_key"] == "transactions"
    assert "closing_balance" in items["bank_statement"]["fields"]
    assert "payee.gstin" in items["payment_advice"]["fields"]

    tpl = api.post(
        "/api/templates",
        json={"name": "Bank", "doc_type": "bank_statement", "fields": ["account.account_number", "closing_balance"]},
        headers=auth(tokens),
    )
    assert tpl.status_code == 201, tpl.text
    bad = api.post("/api/templates", json={"name": "X", "doc_type": "nope"}, headers=auth(tokens))
    assert bad.status_code == 400


def test_public_api_takes_any_registered_type(api):
    tokens = signup(api, "pubtype@example.com")
    key = {"X-API-Key": api.post("/api/api-keys", json={"name": "k"}, headers=auth(tokens)).json()["key"]}
    with statement_engine():
        created = api.post(
            "/api/public/v1/extractions",
            headers=key,
            files={
                "file": ("s.csv", b"Date,Narration,Debit,Credit,Balance\n03/10/2026,NEFT,,5000,15000\n", "text/csv")
            },
            data={"doc_type": "bank_statement"},
        )
        assert created.status_code == 202, created.text
        _run_worker(api, _tenant(api, tokens), created.json()["id"])
    polled = api.get(f"/api/public/v1/extractions/{created.json()['id']}", headers=key).json()
    assert polled["doc_type"] == "bank_statement" and polled["status"] == "completed"


class _ChequeResult(BaseModel):
    cheque_number: str | None = None
    lines: list[_ChequeLine] = []


class _ChequeLine(BaseModel):
    note: str | None = None


_ChequeResult.model_rebuild()


def test_new_type_needs_no_route_edits(make_api):
    """What a new package's doc_type.py does, done inline: the app then serves it."""
    register_document_type(
        DocumentTypeSpec(
            name="cheque",
            slug="cheques",
            label="Cheque",
            description="test type",
            extractor=lambda settings: None,  # type: ignore[arg-type,return-value]
            result_schema=ResultSchema(_ChequeResult, _ChequeLine, line_items_key="lines"),
        )
    )
    try:
        api = make_api()
        tokens = signup(api, "cheque@example.com")
        upload = api.post(
            "/api/cheques/upload",
            headers=auth(tokens),
            files={"file": ("c.pdf", make_pdf("Cheque"), "application/pdf")},
        )
        assert upload.status_code == 201 and upload.json()["doc_type"] == "cheque"
        assert api.get("/api/cheques", headers=auth(tokens)).json()["items"][0]["id"] == upload.json()["id"]
        names = {t["name"] for t in api.get("/api/doc-types", headers=auth(tokens)).json()["items"]}
        assert "cheque" in names
    finally:
        _TYPES.pop("cheque", None)
