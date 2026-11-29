from __future__ import annotations

import asyncio

import httpx2
import pymupdf
import pytest

from src.common.config.settings import LightOcrSettings, Settings
from src.extraction.engines.base import EngineError
from src.extraction.engines.lightocr import (
    UNGROUNDED_CONFIDENCE,
    LightOcrEngine,
    OcrLine,
    grounding,
    invoice_output_path,
    layout_text,
    to_page_images,
)
from src.extraction.engines.router import EngineRouter, EngineSlot
from src.extraction.engines.slots import build_engine_slots
from tests.fakes import FakeEngine, request


def _line(text: str, x: float, y: float, confidence: float = 0.98) -> dict:
    width = 12 * len(text)
    return {
        "id": text,
        "text": text,
        "confidence": confidence,
        "box": [{"x": x, "y": y}, {"x": x + width, "y": y}, {"x": x + width, "y": y + 20}, {"x": x, "y": y + 20}],
    }


INVOICE_LINES = [
    _line("TAX INVOICE", 100, 40),
    _line("Invoice No: SE/25-26/1741", 100, 80),
    _line("GSTIN: 27AAPFU0939F1ZV", 100, 120),
    _line("Description", 100, 200),
    _line("Amount", 600, 202),
    _line("PP Woven Bags", 100, 240),
    _line("8,000.00", 600, 241),
    _line("Grand Total: 11,800.00", 400, 300, confidence=0.91),
]


def _pdf(pages: int = 1) -> bytes:
    document = pymupdf.open()
    for index in range(pages):
        document.new_page().insert_text((72, 72), f"page {index + 1}")
    return document.tobytes()


def _engine(handler, text_engine: FakeEngine, **settings) -> LightOcrEngine:
    config = LightOcrSettings(url="http://lightocr:3000", **settings)
    return LightOcrEngine(config, text_engine, transport=httpx2.MockTransport(handler))


def test_layout_keeps_rows_and_columns():
    lines = [OcrLine.from_json(item) for item in INVOICE_LINES]
    text = layout_text([line for line in lines if line])
    rows = text.splitlines()
    assert rows[0] == "TAX INVOICE"
    header = next(row for row in rows if row.startswith("Description"))
    item = next(row for row in rows if row.startswith("PP Woven Bags"))
    # Same row, and the amount sits under its column heading.
    assert header.index("Amount") == item.index("8,000.00")


def test_grounding_scores_found_and_guessed_values():
    lines = [OcrLine.from_json(item) for item in INVOICE_LINES]
    blocks = {
        "invoice": {
            "invoice_number": "SE/25-26/1741",
            "extracted_gstin": "27AAPFU0939F1ZV",
            "invoice_total": 11800,
            "po_number": "PO-9999",  # not on the page
            "invoice_date": "2026-11-05",  # dates are reformatted by the model, so not checked
            "is_e_invoice": False,
        }
    }
    scores = grounding(blocks, [line for line in lines if line], "invoice")
    assert scores["invoice.invoice_number"] == 0.98
    assert scores["invoice.invoice_total"] == 0.91  # "11,800.00" matches 11800
    assert scores["po_number"] == UNGROUNDED_CONFIDENCE
    assert "invoice.invoice_date" not in scores
    assert "invoice.is_e_invoice" not in scores
    assert scores["gstin"] == 0.98  # extracted_gstin is reported as "gstin"


def test_invoice_paths_map_to_output_fields():
    assert invoice_output_path("items.item_info.3.amount") == "line_items.3.amount"
    assert invoice_output_path("fs.fs_supplier_info.supplier_gstin") == "supplier.gstin"
    assert invoice_output_path("fs.fs_buyer_info.buyer_name") == "buyer.name"
    assert invoice_output_path("invoice.invoice_number") == "invoice.invoice_number"
    lines = [OcrLine.from_json(_line("PP Woven Bags 8,000.00", 0, 0))]
    scores = grounding({"items": {"item_info": [{"amount": 8000}]}}, lines, "invoice")
    assert scores == {"line_items.0.amount": 0.98}


def test_grounding_paths_for_schema_types_drop_the_block_name():
    lines = [OcrLine.from_json(_line("Closing balance 52,000.00", 0, 0))]
    scores = grounding({"bank_statement": {"closing_balance": 52000.0}}, lines, "bank_statement")
    assert scores == {"closing_balance": 0.98}


def test_pdf_pages_render_and_long_documents_are_refused():
    pages = to_page_images(_pdf(2), "application/pdf", dpi=100, max_pages=5)
    assert [mime for _, mime in pages] == ["image/png", "image/png"]
    assert pages[0][0].startswith(b"\x89PNG")
    with pytest.raises(EngineError) as too_long:
        to_page_images(_pdf(3), "application/pdf", dpi=100, max_pages=2)
    assert too_long.value.error_code == "lightocr_too_many_pages"
    assert to_page_images(b"jpeg-bytes", "image/jpeg", dpi=100, max_pages=1) == [(b"jpeg-bytes", "image/jpeg")]


async def test_ocr_text_goes_to_the_text_engine_and_is_grounded():
    seen = []

    def handler(req: httpx2.Request) -> httpx2.Response:
        seen.append(req)
        return httpx2.Response(200, json={"lines": INVOICE_LINES})

    text_engine = FakeEngine("gemini")
    engine = _engine(handler, text_engine)
    output = await engine.extract(request(_pdf(2)))

    assert len(seen) == 2 and str(seen[0].url) == "http://lightocr:3000/api/v1/ocr"
    assert b'name="image"' in seen[0].content
    sent = text_engine.last_request
    assert sent.mime_type == "text/plain"
    transcript = sent.file_bytes.decode()
    assert "## Page 1" in transcript and "## Page 2" in transcript and "SE/25-26/1741" in transcript
    assert output.engine == "lightocr"
    assert output.model_version == "light-ocr+gemini-v1"
    assert [c.name for c in output.calls] == ["lightocr_ocr", "lightocr_ocr", "gemini_call"]
    assert output.confidence["invoice.invoice_number"] == 0.98
    assert output.cost_usd == 0.0008


async def test_spreadsheets_skip_ocr():
    def handler(req: httpx2.Request) -> httpx2.Response:  # pragma: no cover - must not be called
        raise AssertionError("OCR called for text input")

    text_engine = FakeEngine("gemini")
    output = await _engine(handler, text_engine).extract(request(b"a\tb", mime_type="text/plain"))
    assert text_engine.last_request.file_bytes == b"a\tb"
    assert output.engine == "lightocr"


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx2.Response(500, json={"error": "internal_error"}), "lightocr_http_error"),
        (httpx2.Response(200, json={"nope": []}), "lightocr_bad_response"),
        (httpx2.Response(200, json={"lines": []}), "lightocr_no_text"),
        (httpx2.Response(200, json={"lines": [_line("blurry", 0, 0, confidence=0.3)]}), "lightocr_unreadable"),
    ],
)
async def test_failures_hand_off(response: httpx2.Response, code: str):
    text_engine = FakeEngine("gemini")
    with pytest.raises(EngineError) as failed:
        await _engine(lambda _: response, text_engine).extract(request(_pdf()))
    assert failed.value.error_code == code
    assert text_engine.calls == 0


async def test_poorly_grounded_result_falls_back_to_gemini_vision():
    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"lines": [_line("Unrelated words only", 0, 0)]})

    lightocr = _engine(handler, FakeEngine("gemini"))
    vision = FakeEngine("gemini")
    router = EngineRouter([EngineSlot(lightocr, 5, min_confidence=0.75), EngineSlot(vision, 5)])
    output, attempts = await router.run(request(_pdf()))
    assert [a.outcome for a in attempts] == ["low_confidence", "ok"]
    assert output.engine == "gemini" and vision.calls == 1


def test_slot_order_and_lightocr_needs_gemini(monkeypatch):
    monkeypatch.setattr("src.extraction.engines.slots.GeminiClient", lambda settings: object())
    gemini = {"credentials_json": '{"type": "service_account"}'}
    settings = Settings(
        lightocr={"url": "http://lightocr:3000"},
        gemini=gemini,
        extraction={"engine_order": ["lightocr", "inhouse", "gemini"]},
    )
    slots = build_engine_slots(settings, lambda client, cost: FakeEngine("gemini"))
    assert [slot.engine.name for slot in slots] == ["lightocr", "gemini"]
    assert slots[0].min_confidence == 0.75

    without_gemini = Settings(lightocr={"url": "http://lightocr:3000"})
    assert build_engine_slots(without_gemini, lambda client, cost: FakeEngine("gemini")) == []


async def test_busy_sidecar_is_retried_and_pages_share_slots(monkeypatch):
    monkeypatch.setattr("src.extraction.engines.lightocr.BUSY_RETRY_SECONDS", 5.0)
    in_flight = {"now": 0, "max": 0}
    answers = iter([httpx2.Response(429, json={"error": "too_many_uploads"})])

    async def handler(req: httpx2.Request) -> httpx2.Response:
        in_flight["now"] += 1
        in_flight["max"] = max(in_flight["max"], in_flight["now"])
        await asyncio.sleep(0.01)
        in_flight["now"] -= 1
        return next(answers, None) or httpx2.Response(200, json={"lines": INVOICE_LINES})

    engines = [_engine(handler, FakeEngine("gemini"), concurrency=2) for _ in range(3)]
    outputs = await asyncio.gather(*(e.extract(request(_pdf(2))) for e in engines))
    assert [o.engine for o in outputs] == ["lightocr"] * 3  # the 429 was waited out
    assert in_flight["max"] <= 2  # six pages from three jobs, never more than the sidecar's capacity


async def test_sidecar_still_busy_after_the_deadline_hands_off(monkeypatch):
    monkeypatch.setattr("src.extraction.engines.lightocr.BUSY_RETRY_SECONDS", 0.3)
    engine = _engine(lambda _: httpx2.Response(429, json={"error": "too_many_uploads"}), FakeEngine("gemini"))
    with pytest.raises(EngineError) as busy:
        await engine.extract(request(_pdf()))
    assert busy.value.error_code == "lightocr_http_error"


def test_configured_engine_names_reads_settings_only():
    from src.extraction.engines.slots import configured_engine_names

    gemini = {"credentials_json": '{"type": "service_account"}'}
    full = Settings(lightocr={"url": "http://lightocr:3000"}, gemini=gemini)
    assert configured_engine_names(full) == ["lightocr", "gemini"]
    assert configured_engine_names(Settings(lightocr={"url": "http://lightocr:3000"})) == []  # needs Gemini
    assert configured_engine_names(Settings(extraction={"engine_order": ["loadtest"]})) == ["loadtest"]
