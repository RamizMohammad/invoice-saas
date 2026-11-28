from __future__ import annotations

import json

import httpx2
import pytest
from pydantic import SecretStr

from src.common.config.settings import InHouseEngineSettings
from src.common.errors.classify import classify_exception
from src.engine.extraction.engines.base import EngineError
from src.engine.extraction.engines.inhouse import InHouseEngine
from src.engine.extraction.engines.router import AllEnginesFailedError, EngineRouter, EngineSlot
from tests.fakes import FakeEngine, blocks, request


async def test_first_engine_answers():
    first, second = FakeEngine("inhouse"), FakeEngine("gemini")
    output, attempts = await EngineRouter([EngineSlot(first, 5), EngineSlot(second, 5)]).run(request())
    assert output.engine == "inhouse"
    assert [a.outcome for a in attempts] == ["ok"]
    assert second.calls == 0


async def test_falls_back_on_error_and_timeout():
    broken = FakeEngine("inhouse", raises=EngineError("inhouse_http_error", "boom"))
    slow = FakeEngine("slow", delay=1)
    good = FakeEngine("gemini")
    router = EngineRouter([EngineSlot(broken, 5), EngineSlot(slow, 0.05), EngineSlot(good, 5)])
    output, attempts = await router.run(request())
    assert output.engine == "gemini"
    assert [(a.engine, a.outcome, a.error_code) for a in attempts] == [
        ("inhouse", "error", "inhouse_http_error"),
        ("slow", "timeout", "engine_timeout"),
        ("gemini", "ok", None),
    ]


async def test_low_confidence_tries_next_and_keeps_result_if_next_fails():
    unsure = FakeEngine("inhouse", confidence={"invoice.invoice_number": 0.5, "gstin": 0.6})
    good = FakeEngine("gemini")
    output, attempts = await EngineRouter([EngineSlot(unsure, 5, 0.8), EngineSlot(good, 5)]).run(request())
    assert output.engine == "gemini"
    assert attempts[0].outcome == "low_confidence"
    assert attempts[0].mean_confidence == 0.55

    failing = FakeEngine("gemini", raises=RuntimeError("down"))
    output, attempts = await EngineRouter([EngineSlot(unsure, 5, 0.8), EngineSlot(failing, 5)]).run(request())
    assert output.engine == "inhouse"
    assert [a.outcome for a in attempts] == ["low_confidence", "error"]


async def test_all_failed_and_none_configured():
    with pytest.raises(AllEnginesFailedError) as failed:
        await EngineRouter([EngineSlot(FakeEngine(raises=TimeoutError()), 5)]).run(request())
    assert failed.value.error_code == "timeout"
    assert len(failed.value.attempts) == 1

    with pytest.raises(AllEnginesFailedError) as none:
        await EngineRouter([]).run(request())
    assert none.value.error_code == "no_engine_configured"


def _inhouse(handler) -> InHouseEngine:
    settings = InHouseEngineSettings(url="https://ocr.internal/extract", api_key=SecretStr("secret-key"))
    return InHouseEngine(settings, transport=httpx2.MockTransport(handler))


async def test_inhouse_engine_contract():
    seen = {}

    def handler(req: httpx2.Request) -> httpx2.Response:
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx2.Response(
            200,
            json={"model_version": "ocr-1", "blocks": blocks(), "confidence": {"invoice.invoice_number": 1.4}},
        )

    output = await _inhouse(handler).extract(request(excluded_pans=["AAAPL1234C"]))
    assert seen["auth"] == "Bearer secret-key"
    assert seen["body"]["doc_type"] == "invoice"
    assert seen["body"]["options"] == {"excluded_pans": ["AAAPL1234C"]}
    assert seen["body"]["file_base64"]
    assert output.model_version == "ocr-1"
    assert output.blocks["invoice"]["invoice_number"] == "SE/25-26/1741"
    assert output.confidence == {"invoice.invoice_number": 1.0}  # clamped to 0..1


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx2.Response(500, text="oops"), "inhouse_http_error"),
        (httpx2.Response(200, text="not json"), "inhouse_bad_response"),
        (httpx2.Response(200, json={"blocks": {"invoice": None}}), "inhouse_empty_result"),
    ],
)
async def test_inhouse_engine_errors(response, code):
    with pytest.raises(EngineError) as error:
        await _inhouse(lambda _: response).extract(request())
    assert error.value.error_code == code
    assert classify_exception(error.value)[1] == code


def test_classify_genai_errors_by_status():
    from google.genai import errors

    quota = errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    server = errors.ServerError(503, {"error": {"message": "down", "status": "UNAVAILABLE"}})
    assert classify_exception(quota)[1] == "gemini_quota_exceeded"
    assert classify_exception(server)[1] == "gemini_unavailable"
    assert classify_exception(json.JSONDecodeError("x", "y", 0))[1] == "json_parse_error"
    assert classify_exception(ValueError("x"))[1] == "data_value_error"
