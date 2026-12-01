"""Our model first, Gemini when it is down; the model's HTTP contract."""

from __future__ import annotations

import json

import httpx2
import pytest

from src.common.config.settings import LightOcrSettings, Settings
from src.common.errors.classify import classify_exception
from src.extraction.doc_types import configured_engine_names
from src.extraction.extraction import InvoiceEngine, InvoiceExtractor, build_invoice_extractor
from src.extraction.model_client import ModelClient
from src.extraction.models.outcome import EngineError, ExtractionStatus
from src.extraction.postprocess.qr import FileProcessor
from tests.factories import make_pdf
from tests.fakes import FS_BLOCK, INVOICE_BLOCK, ITEMS_BLOCK, FakeEngine, request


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


# --------------------------------------------------------------------------
# The model's HTTP contract (src/extraction/model_client.py)
# --------------------------------------------------------------------------


def _client(handler) -> ModelClient:
    return ModelClient(LightOcrSettings(url="http://lightocr:3000/"), transport=httpx2.MockTransport(handler))


async def test_model_gets_prompt_schema_and_file_and_returns_json():
    seen: list[httpx2.Request] = []
    # Answer by the schema sent: each of the three prompts has its own.
    answers = {"fs_supplier_info": FS_BLOCK, "item_info": ITEMS_BLOCK, "extracted_gstin": INVOICE_BLOCK}

    def handler(req: httpx2.Request) -> httpx2.Response:
        seen.append(req)
        schema = req.content.decode("latin-1").split('name="schema"')[1]
        data = next(v for k, v in answers.items() if k in schema)
        return httpx2.Response(200, json=data, headers={"X-Model-Version": "ocr-2026-12"})

    engine = InvoiceEngine("lightocr", _client(handler))
    output = await engine.extract(request())

    assert len(seen) == 3
    assert {str(r.url) for r in seen} == {"http://lightocr:3000/api/v1/extract"}
    body = seen[0].content.decode("latin-1")
    for part in ('name="file"', 'name="prompt"', 'name="schema"', "application/pdf", "%PDF-1.4 fake"):
        assert part in body
    assert output.engine == "lightocr" and output.model_version == "ocr-2026-12"
    assert output.blocks["invoice"]["invoice_number"] == INVOICE_BLOCK["invoice_number"]
    assert output.cost_usd == 0


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (httpx2.Response(500, text="oops"), "model_http_error"),
        (httpx2.Response(200, text="not json"), "model_bad_response"),
        (httpx2.Response(200, json=[1, 2]), "model_bad_response"),
    ],
)
def test_model_errors(answer, code):
    with pytest.raises(EngineError) as error:
        _client(lambda _: answer).generate_json(
            file_bytes=b"x", mime_type="application/pdf", prompt="p", response_schema={}
        )
    assert error.value.error_code == code
    assert classify_exception(error.value)[1] == code


def test_model_unreachable():
    def handler(_: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    with pytest.raises(EngineError) as error:
        _client(handler).generate_json(file_bytes=b"x", mime_type="application/pdf", prompt="p", response_schema={})
    assert error.value.error_code == "model_unavailable"


def test_classify_genai_errors_by_status():
    from google.genai import errors

    quota = errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    server = errors.ServerError(503, {"error": {"message": "down", "status": "UNAVAILABLE"}})
    assert classify_exception(quota)[1] == "gemini_quota_exceeded"
    assert classify_exception(server)[1] == "gemini_unavailable"
    assert classify_exception(json.JSONDecodeError("x", "y", 0))[1] == "json_parse_error"
    assert classify_exception(ValueError("x"))[1] == "data_value_error"
