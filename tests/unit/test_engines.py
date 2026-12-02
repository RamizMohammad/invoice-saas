"""light-ocr rules first, Gemini when they fail."""

from __future__ import annotations

import json

from src.config import Settings
from src.extraction.doc_types import configured_engine_names
from src.extraction.errors import classify_exception
from src.extraction.extraction import InvoiceExtractor, build_invoice_extractor
from src.extraction.models.outcome import EngineError, ExtractionStatus
from src.extraction.postprocess.qr import FileProcessor
from tests.factories import make_pdf
from tests.fakes import FakeEngine, request


def _extractor(*engines: FakeEngine) -> InvoiceExtractor:
    return InvoiceExtractor(list(engines), FileProcessor(pdf_dpi=100), default_confidence=0.85)


async def test_model_answers_and_gemini_is_not_called():
    model, gemini = FakeEngine("lightocr"), FakeEngine("gemini")
    outcome = await _extractor(model, gemini).extract(request(file_bytes=make_pdf("x")))
    assert outcome.engine == "lightocr"
    assert [a.outcome for a in outcome.attempts] == ["ok"]
    assert gemini.calls == 0


async def test_model_down_falls_back_to_gemini():
    model = FakeEngine("lightocr", raises=EngineError("model_unavailable", "The extraction model is unreachable."))
    outcome = await _extractor(model, FakeEngine("gemini")).extract(request(file_bytes=make_pdf("x")))
    assert outcome.status is ExtractionStatus.SUCCESS
    assert outcome.engine == "gemini"
    assert [(a.engine, a.outcome, a.error_code) for a in outcome.attempts] == [
        ("lightocr", "error", "model_unavailable"),
        ("gemini", "ok", None),
    ]


async def test_both_down_is_an_error_and_none_configured_too():
    down = _extractor(FakeEngine("lightocr", raises=TimeoutError()), FakeEngine("gemini", raises=TimeoutError()))
    outcome = await down.extract(request(file_bytes=make_pdf("x")))
    assert outcome.status is ExtractionStatus.ERROR
    assert [a.outcome for a in outcome.attempts] == ["timeout", "timeout"]

    none = await _extractor().extract(request(file_bytes=make_pdf("x")))
    assert none.status is ExtractionStatus.ERROR
    assert none.error_code == "no_engine_configured"


def test_engines_come_from_settings():
    assert configured_engine_names(Settings()) == []
    settings = Settings(lightocr={"url": "http://lightocr:3000"})
    assert configured_engine_names(settings) == ["lightocr"]
    assert build_invoice_extractor(settings).engine_names == ["lightocr"]


def test_classify_genai_errors_by_status():
    from google.genai import errors

    quota = errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    server = errors.ServerError(503, {"error": {"message": "down", "status": "UNAVAILABLE"}})
    assert classify_exception(quota)[1] == "gemini_quota_exceeded"
    assert classify_exception(server)[1] == "gemini_unavailable"
    assert classify_exception(json.JSONDecodeError("x", "y", 0))[1] == "json_parse_error"
    assert classify_exception(ValueError("x"))[1] == "data_value_error"
