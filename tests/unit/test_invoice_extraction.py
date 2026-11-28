from __future__ import annotations

import json

import pytest

from src.common.config.settings import Environment, GeminiSettings
from src.common.llm.gemini import CostCalculator, GeminiCallResult
from src.document_types.invoice.extraction.gemini_engine import GeminiInvoiceEngine
from src.document_types.invoice.extraction.pipeline import InvoiceExtractor
from src.document_types.invoice.qr.file_processor import FileProcessor
from src.engine.extraction.engines.router import EngineRouter, EngineSlot
from src.engine.extraction.models.outcome import ExtractionStatus, FieldSource
from tests.factories import make_einvoice_qr_png, make_pdf, make_pdf_with_image
from tests.fakes import FS_BLOCK, INVOICE_BLOCK, ITEMS_BLOCK, FakeEngine, blocks, request


class FakeGeminiClient:
    model = "gemini-test"

    def __init__(self, fail: dict[str, BaseException] | None = None) -> None:
        self.fail = fail or {}
        self.prompts: dict[str, str] = {}
        self.calls: list[dict] = []

    def generate_json(self, **kwargs) -> GeminiCallResult:
        context = kwargs["context"]
        self.calls.append(kwargs)
        self.prompts[context] = kwargs["prompt"]
        if context in self.fail:
            raise self.fail[context]
        data = {"bulk_invoice_data": INVOICE_BLOCK, "bulk_fs_data": FS_BLOCK, "bulk_invoice_items": ITEMS_BLOCK}[
            context
        ]
        return GeminiCallResult(dict(data), 1_000_000, 100_000, 0, json.dumps(data))


def _engine(client: FakeGeminiClient) -> GeminiInvoiceEngine:
    return GeminiInvoiceEngine(
        client, CostCalculator(GeminiSettings()), application="Extraction Platform", environment=Environment.TEST
    )


async def test_gemini_engine_runs_three_calls_like_the_base():
    client = FakeGeminiClient()
    output = await _engine(client).extract(request(excluded_pans=["aaapl1234c"]))

    assert set(output.blocks) == {"invoice", "fs", "items"}
    assert output.errors == {}
    assert len(output.calls) == 3
    by_context = {call["context"]: call for call in client.calls}
    assert by_context["bulk_invoice_data"]["max_output_tokens"] == 8192
    assert by_context["bulk_invoice_items"]["max_output_tokens"] == 65535
    assert by_context["bulk_invoice_items"]["repair"] is True
    assert by_context["bulk_invoice_data"]["repair"] is False
    assert by_context["bulk_invoice_data"]["labels"]["tenant"] == "ten_test"
    # 3M input at $0.30/M + 0.3M output at $2.50/M
    assert output.cost_usd == pytest.approx(0.9 + 0.75)

    invoice_prompt = client.prompts["bulk_invoice_data"]
    assert 'REJECT** if GSTIN contains "AAAPL1234C"' in invoice_prompt
    assert "provided_gstin" not in invoice_prompt
    assert "{current_date}" not in invoice_prompt
    item_prompt = client.prompts["bulk_invoice_items"]
    assert "SCHEMA_PLACEHOLDER" not in item_prompt and '"item_info"' in item_prompt
    assert "product_id" not in item_prompt and "DB" not in item_prompt


async def test_gemini_engine_no_exclusions_by_default():
    client = FakeGeminiClient()
    await _engine(client).extract(request())
    assert "REJECT** if GSTIN contains" not in client.prompts["bulk_invoice_data"]


async def test_gemini_items_and_fs_are_soft_failures_invoice_is_hard():
    client = FakeGeminiClient(fail={"bulk_invoice_items": json.JSONDecodeError("bad", "x", 0)})
    output = await _engine(client).extract(request())
    assert output.blocks["items"] is None
    assert "JSON parse error" in output.errors["items"]
    assert output.blocks["invoice"] is not None

    with pytest.raises(ValueError):
        await _engine(FakeGeminiClient(fail={"bulk_invoice_data": ValueError("empty")})).extract(request())


def _extractor(engine: FakeEngine) -> InvoiceExtractor:
    return InvoiceExtractor(EngineRouter([EngineSlot(engine, 5)]), FileProcessor(), default_confidence=0.85)


async def test_pipeline_success_maps_and_normalises():
    outcome = await _extractor(FakeEngine("gemini")).extract(request(file_bytes=make_pdf("Tax Invoice")))
    assert outcome.status is ExtractionStatus.SUCCESS
    result = outcome.result
    assert result["gstin"] == "27AAPFU0939F1ZV"
    assert result["invoice"]["invoice_date"] == "2026-11-05"
    assert result["invoice"]["invoice_total"] == 11800
    assert result["invoice"]["transport_details"]["awb_number"] is None
    assert result["po_number"] == "PO-7781"
    assert result["supplier"]["name"] == "Chennai Poly Pack Private Limited"
    assert result["document_flags"]["is_original_invoice"] is True
    assert result["gst"]["igst_rate"] == 18
    assert result["signature"]["signatory_name"] == "for Chennai Poly-Pack Pvt. Ltd."
    assert result["signature"]["name_matches_supplier"] is True
    assert result["signature"]["is_digitally_signed"] is False
    assert result["extracted_item_count"] == 2
    assert result["line_items"][0]["unit"] == "KG"
    assert result["line_items"][1]["hsn_code"] is None

    fields = outcome.fields
    assert fields["invoice.invoice_number"].confidence == 0.85
    assert fields["invoice.transport_details.awb_number"].confidence == 0.0
    assert fields["gstin"].source is FieldSource.MODEL
    assert fields["signature.is_digitally_signed"].source is FieldSource.DERIVED
    assert outcome.line_items[0]["quantity"].value == 10
    assert outcome.usage.input_tokens == 1000
    assert outcome.engine == "gemini"


async def test_pipeline_qr_corrects_model_reads():
    misread = blocks()
    misread["invoice"].update(extracted_gstin="27AAPFU0939F1Z8", invoice_number="INV/QR/0O1", invoice_total=11000)
    pdf = make_pdf_with_image(make_einvoice_qr_png(), "Tax Invoice")

    outcome = await _extractor(FakeEngine(output_blocks=misread)).extract(request(file_bytes=pdf))
    result, fields = outcome.result, outcome.fields
    assert result["gstin"] == "27AAPFU0939F1ZV"
    assert result["invoice"]["invoice_number"] == "INV/QR/001"
    assert result["invoice"]["invoice_total"] == 11800
    assert result["invoice"]["invoice_date"] == "2026-11-05"
    assert result["irn"] == "a" * 64
    assert result["is_e_invoice"] is True
    assert fields["gstin"].source is FieldSource.QR
    assert fields["gstin"].confidence == 0.99
    assert fields["buyer.gstin"].source is FieldSource.QR


async def test_pipeline_repairs_gstin_checksum_without_qr():
    misread = blocks()
    misread["invoice"]["extracted_gstin"] = "27AAPFU0939F1ZX"
    outcome = await _extractor(FakeEngine(output_blocks=misread)).extract(request(file_bytes=make_pdf("x")))
    assert outcome.result["gstin"] == "27AAPFU0939F1ZV"
    assert outcome.fields["gstin"].source is FieldSource.CHECKSUM
    assert outcome.fields["gstin"].confidence == 0.75


async def test_pipeline_partial_and_error_statuses():
    partial = await _extractor(
        FakeEngine(output_blocks=blocks(items=None), errors={"items": "Item-level extraction skipped"})
    ).extract(request(file_bytes=make_pdf("x")))
    assert partial.status is ExtractionStatus.PARTIAL_SUCCESS
    assert [w.code for w in partial.warnings] == ["items_extraction_failed"]
    assert partial.result["line_items"] == []

    no_fs = await _extractor(FakeEngine(output_blocks=blocks(fs=None), errors={"fs": "skipped"})).extract(
        request(file_bytes=make_pdf("x"))
    )
    assert no_fs.result["supplier"] is None
    assert "supplier.name" not in no_fs.fields

    empty = await _extractor(FakeEngine(output_blocks=blocks(invoice=None))).extract(request(file_bytes=make_pdf("x")))
    assert empty.status is ExtractionStatus.ERROR
    assert empty.error_code == "engine_empty_result"

    crashed = await _extractor(FakeEngine(raises=ValueError("Gemini returned empty response"))).extract(
        request(file_bytes=make_pdf("x"))
    )
    assert crashed.status is ExtractionStatus.ERROR
    assert crashed.error_code == "data_value_error"
    assert crashed.error_detail == "Gemini returned empty response"
    assert [a.outcome for a in crashed.attempts] == ["error"]


async def test_pipeline_uses_engine_confidence_and_caps_bad_values():
    data = blocks()
    data["fs"]["fs_supplier_info"]["supplier_pan"] = "AAPF0939F"  # 9 characters
    engine = FakeEngine(output_blocks=data, confidence={"invoice.invoice_number": 0.97, "supplier.pan": 0.95})
    outcome = await _extractor(engine).extract(request(file_bytes=make_pdf("x")))
    assert outcome.fields["invoice.invoice_number"].confidence == 0.97
    assert outcome.fields["supplier.pan"].confidence == 0.40
