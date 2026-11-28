"""Document types: adding one is one new package, with no edits to the API."""

from __future__ import annotations

import copy
from contextlib import contextmanager

from pydantic import BaseModel

from src.document_types.bank_statement.checks import check_balances
from src.extraction.engines.router import EngineRouter, EngineSlot
from src.extraction.generic.extractor import SchemaExtractor
from src.extraction.registry import (
    _TYPES,
    DocumentTypeSpec,
    ResultSchema,
    override_extractor,
    register_document_type,
)
from tests.factories import STATEMENT_ROWS, make_pdf, make_xlsx
from tests.fakes import FakeEngine
from tests.integration.conftest import create, run_worker
from tests.statement_fixtures import STATEMENT_BLOCK

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@contextmanager
def statement_engine():
    from src.document_types.bank_statement.models import BankStatementExtraction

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
    with statement_engine():
        created = create(
            api,
            make_xlsx(STATEMENT_ROWS),
            filename="statement.xlsx",
            content_type="application/octet-stream",
            doc_type="bank_statement",
        )
        assert created.status_code == 202, created.text
        body = created.json()
        assert body["doc_type"] == "bank_statement"
        assert body["file"]["content_type"] == XLSX_MIME and body["file"]["page_count"] == 1
        doc_id = body["id"]
        assert run_worker(api, doc_id) == "SUCCESS"

    result = api.get(f"/v1/extractions/{doc_id}").json()["result"]
    assert result["fields"]["closing_balance"]["value"] == 13000.0
    assert result["line_items"][1]["debit"]["value"] == 2000.0
    assert result["warnings"] == []

    # Corrections and export work on the type's own line items ("transactions").
    patched = api.patch(
        f"/v1/extractions/{doc_id}/fields", json={"line_items": [{"index": 0, "values": {"reference": "UTR001-A"}}]}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["result"]["line_items"][0]["reference"]["value"] == "UTR001-A"
    csv_export = api.get(f"/v1/extractions/{doc_id}/export?format=csv").text
    assert "UTR001-A" in csv_export and "line_items.debit" in csv_export

    # Invoices refuse spreadsheets.
    refused = create(api, make_xlsx(STATEMENT_ROWS), filename="s.xlsx", content_type=XLSX_MIME)
    assert refused.status_code == 415 and "Excel" not in refused.json()["error"]["message"]


def test_bank_statement_from_csv(api):
    with statement_engine():
        created = create(
            api,
            b"Date,Narration,Debit,Credit,Balance\n03/10/2026,NEFT,,5000,15000\n",
            filename="s.csv",
            content_type="text/csv",
            doc_type="bank_statement",
        )
        assert created.status_code == 202, created.text
        run_worker(api, created.json()["id"])
    polled = api.get(f"/v1/extractions/{created.json()['id']}").json()
    assert polled["doc_type"] == "bank_statement" and polled["status"] == "completed"


def test_doc_types_route(api):
    items = {t["name"]: t for t in api.get("/v1/doc-types").json()["items"]}
    assert set(items) == {"invoice", "bank_statement", "payment_advice"}
    assert items["bank_statement"]["line_items_key"] == "transactions"
    assert XLSX_MIME in items["bank_statement"]["mime_types"]
    assert "closing_balance" in items["bank_statement"]["fields"]
    assert "payee.gstin" in items["payment_advice"]["fields"]


class _ChequeResult(BaseModel):
    cheque_number: str | None = None
    lines: list[_ChequeLine] = []


class _ChequeLine(BaseModel):
    note: str | None = None


_ChequeResult.model_rebuild()


def test_new_type_needs_no_api_edits(make_api):
    """What a new package's doc_type.py does, done inline: the API then serves it."""
    cheque_engine = FakeEngine("gemini", output_blocks={"cheque": {"cheque_number": "000123", "lines": []}})
    register_document_type(
        DocumentTypeSpec(
            name="cheque",
            label="Cheque",
            description="test type",
            extractor=lambda settings: None,  # type: ignore[arg-type,return-value]
            result_schema=ResultSchema(_ChequeResult, _ChequeLine, line_items_key="lines"),
        )
    )
    extractor = SchemaExtractor(
        doc_type="cheque",
        router=EngineRouter([EngineSlot(cheque_engine, 5)]),
        result_model=_ChequeResult,
        line_items_key="lines",
        default_confidence=0.85,
    )
    try:
        api = make_api()
        with override_extractor("cheque", extractor):
            created = create(api, make_pdf("Cheque"), doc_type="cheque")
            assert created.status_code == 202, created.text
            assert created.json()["doc_type"] == "cheque"
            assert run_worker(api, created.json()["id"]) == "SUCCESS"
        result = api.get(f"/v1/extractions/{created.json()['id']}").json()["result"]
        assert result["fields"]["cheque_number"]["value"] == "000123"
        assert "cheque" in {t["name"] for t in api.get("/v1/doc-types").json()["items"]}
    finally:
        _TYPES.pop("cheque", None)
