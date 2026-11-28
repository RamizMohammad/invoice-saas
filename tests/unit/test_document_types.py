from __future__ import annotations

import copy

import pytest

from src.document_types import load_document_types
from src.document_types.bank_statement.checks import check_balances
from src.document_types.bank_statement.models import BankStatementExtraction
from src.document_types.payment_advice.doc_type import check_totals
from src.document_types.payment_advice.models import PaymentAdviceExtraction
from src.engine.documents.services.upload_validation import CSV, XLSX, sniff
from src.engine.extraction.engines.router import EngineRouter, EngineSlot
from src.engine.extraction.generic.extractor import SchemaExtractor
from src.engine.extraction.generic.formats import to_engine_input
from src.engine.extraction.generic.schema import coerce, gemini_schema
from src.engine.extraction.registry import document_types, get_document_type
from tests.factories import STATEMENT_ROWS, make_pdf, make_xlsx
from tests.fakes import FakeEngine, request
from tests.statement_fixtures import ADVICE_BLOCK, STATEMENT_BLOCK


def test_types_are_discovered_from_packages():
    load_document_types()
    assert {t.name: t.slug for t in document_types()} == {
        "bank_statement": "bankdoc",
        "invoice": "invoices",
        "payment_advice": "payment-advices",
    }
    assert XLSX in get_document_type("bank_statement").mime_types
    assert XLSX not in get_document_type("invoice").mime_types


def test_gemini_schema_from_model():
    schema = gemini_schema(BankStatementExtraction)
    assert schema["type"] == "OBJECT"
    assert schema["properties"]["opening_balance"] == {"type": "NUMBER", "nullable": True}
    transactions = schema["properties"]["transactions"]
    assert transactions["type"] == "ARRAY" and transactions["items"]["properties"]["debit"]["type"] == "NUMBER"
    assert "Withdrawal" in transactions["items"]["properties"]["debit"]["description"]
    assert schema["properties"]["account"]["properties"]["ifsc"]["type"] == "STRING"


def test_coerce_indian_amounts():
    data = coerce(BankStatementExtraction, STATEMENT_BLOCK)
    assert data["opening_balance"] == 10000.0 and data["closing_balance"] == 13000.0
    assert data["transactions"][0]["credit"] == 5000.0 and data["transactions"][1]["balance"] == 13000.0
    assert coerce(BankStatementExtraction, {"closing_balance": "1,500.00 Dr"})["closing_balance"] == -1500.0
    assert coerce(BankStatementExtraction, {"account": "garbage", "transactions": "x"}) == {
        **{k: None for k in BankStatementExtraction.model_fields},
        "transactions": [],
    }


def test_sniff_and_convert_spreadsheets():
    xlsx = make_xlsx(STATEMENT_ROWS)
    assert sniff(xlsx) == XLSX
    converted = to_engine_input(xlsx, XLSX)
    assert converted.mime_type == "text/plain"
    text = converted.data.decode()
    assert text.startswith("## Sheet: Statement")
    assert "03/10/2026\tNEFT-ABC LTD\tUTR001\t\t5000\t15000" in text

    csv_bytes = b"Date,Narration,Debit,Credit,Balance\n03/10/2026,NEFT,,5000,15000\n"
    assert sniff(csv_bytes) == CSV
    assert to_engine_input(csv_bytes, CSV).data.decode().splitlines()[1] == "03/10/2026\tNEFT\t\t5000\t15000"
    assert sniff(make_pdf("x")) == "application/pdf"
    assert sniff(b"\x00\x01binary") == "application/octet-stream"


def test_balance_checks():
    good = coerce(BankStatementExtraction, STATEMENT_BLOCK)
    assert check_balances(good).warnings == []

    bad = copy.deepcopy(good)
    bad["transactions"][1]["debit"] = 3000.0  # misread: 2000 printed
    post = check_balances(bad)
    codes = {w.code for w in post.warnings}
    assert codes == {"running_balance_mismatch", "closing_balance_mismatch", "total_debits_mismatch"}
    assert post.caps["transactions.1.debit"] == 0.5 and post.caps["closing_balance"] == 0.5


def test_payment_advice_checks():
    data = coerce(PaymentAdviceExtraction, ADVICE_BLOCK)
    assert check_totals(data).warnings == []
    data["lines"][0]["amount_paid"] = 9000.0
    assert {w.code for w in check_totals(data).warnings} == {"line_amount_mismatch", "total_paid_mismatch"}


async def test_schema_extractor_end_to_end():
    spec = get_document_type("bank_statement")
    fake = FakeEngine("gemini", output_blocks={"bank_statement": copy.deepcopy(STATEMENT_BLOCK)})
    extractor = SchemaExtractor(
        doc_type="bank_statement",
        router=EngineRouter([EngineSlot(fake, 5)]),
        result_model=spec.result_schema.result_model,
        line_items_key="transactions",
        default_confidence=0.85,
        hook=check_balances,
    )
    xlsx = make_xlsx(STATEMENT_ROWS)
    outcome = await extractor.extract(request(xlsx, XLSX))
    assert outcome.status == "SUCCESS", outcome.error_detail
    # The engine was given the sheet as text, not the zip.
    assert fake.last_request.mime_type == "text/plain"
    assert outcome.result["statement_period_from"] == "2026-10-01"
    assert outcome.result["statement_period_to"] == "2026-10-31"
    assert outcome.fields["closing_balance"].value == 13000.0
    assert outcome.fields["closing_balance"].confidence == 0.85
    assert outcome.line_items[0]["date"].value == "2026-10-03"
    assert outcome.line_items[1]["debit"].value == 2000.0
    assert outcome.line_items[0]["debit"].confidence == 0.0  # null on a credit row


async def test_schema_extractor_repairs_gstin_and_errors():
    spec = get_document_type("payment_advice")
    fake = FakeEngine("gemini", output_blocks={"payment_advice": copy.deepcopy(ADVICE_BLOCK)})
    extractor = SchemaExtractor(
        doc_type="payment_advice",
        router=EngineRouter([EngineSlot(fake, 5)]),
        result_model=spec.result_schema.result_model,
        line_items_key="lines",
        default_confidence=0.85,
    )
    outcome = await extractor.extract(request())
    assert outcome.fields["payer.gstin"].value == "29AABCU9603R1ZJ" and outcome.fields["payer.gstin"].source == "model"
    payee = outcome.fields["payee.gstin"]
    assert payee.value == "27AAPFU0939F1ZV" and payee.source == "checksum" and payee.confidence == 0.75
    assert outcome.fields["payment_date"].value == "2026-11-12"

    empty = SchemaExtractor(
        doc_type="payment_advice",
        router=EngineRouter([EngineSlot(FakeEngine("gemini", output_blocks={"payment_advice": None}), 5)]),
        result_model=spec.result_schema.result_model,
        line_items_key="lines",
        default_confidence=0.85,
    )
    failed = await empty.extract(request())
    assert failed.status == "ERROR" and failed.error_code == "engine_empty_result"


@pytest.mark.parametrize("name", ["bank_statement", "payment_advice"])
def test_generic_prompt_has_schema(name):
    prompt = get_document_type(name).extractor.prompt(request())
    assert "Return JSON matching this schema" in prompt and "YYYY-MM-DD" in prompt
