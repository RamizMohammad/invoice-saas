"""The extraction container (src/extraction/main.py) and the app's RemoteExtractor talking to it."""

from __future__ import annotations

import httpx2
import pytest

from src.app.core.engine_client import RemoteExtractor
from src.common.config import EngineServiceSettings, Settings
from src.extraction.doc_types import configured_engine_names, get_extractor, override_extractor
from src.extraction.extract import InvoiceExtractor
from src.extraction.main import create_engine_app
from src.extraction.models.outcome import ExtractionStatus
from src.extraction.utils.qr import FileProcessor
from tests.factories import make_pdf
from tests.fakes import FakeEngine, request


def _engine_app(*engines: FakeEngine, key: str | None = "secret"):
    settings = Settings(_env_file=None, engine={"key": key})
    app = create_engine_app(settings)
    extractor = InvoiceExtractor(list(engines), FileProcessor(pdf_dpi=100), default_confidence=0.85)
    return app, extractor


def _remote(app, key: str | None = "secret", **settings) -> RemoteExtractor:
    config = EngineServiceSettings(url="http://extraction:8002", key=key, connect_retries=1, **settings)
    return RemoteExtractor(config, transport=httpx2.ASGITransport(app))


async def test_remote_extraction_round_trip_with_options():
    gemini = FakeEngine("gemini")
    app, extractor = _engine_app(gemini)
    with override_extractor("invoice", extractor):
        outcome = await _remote(app).extract(
            request(file_bytes=make_pdf("Invoice No: X-1"), products=[{"product_id": "1", "product_name": "a"}])
        )
    assert outcome.status is ExtractionStatus.SUCCESS
    assert outcome.engine == "gemini"
    assert outcome.fields["invoice.invoice_number"].value
    assert gemini.last_request.options["products"][0]["product_id"] == "1"
    assert gemini.last_request.mime_type == "application/pdf"


async def test_wrong_key_and_unreachable_service_fail_the_document():
    app, extractor = _engine_app(FakeEngine("gemini"))
    with override_extractor("invoice", extractor):
        denied = await _remote(app, key="wrong").extract(request(file_bytes=make_pdf("x")))
    assert denied.status is ExtractionStatus.ERROR
    assert denied.error_code == "extraction_service_error"
    assert "status=401" in (denied.error_detail or "")

    def refuse(_: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    down = RemoteExtractor(
        EngineServiceSettings(url="http://extraction:8002", connect_retries=1), transport=httpx2.MockTransport(refuse)
    )
    outcome = await down.extract(request(file_bytes=make_pdf("x")))
    assert outcome.error_code == "extraction_service_unavailable"
    assert outcome.attempts[0].engine == "remote"


async def test_engine_service_rejects_bad_options_and_types():
    app, extractor = _engine_app(FakeEngine("gemini"), key=None)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app), base_url="http://e") as client:
        with override_extractor("invoice", extractor):
            bad = await client.post(
                "/v1/extract", files={"file": ("a.pdf", b"%PDF", "application/pdf")}, data={"options": "[1]"}
            )
            unknown = await client.post(
                "/v1/extract", files={"file": ("a.pdf", b"%PDF", "application/pdf")}, data={"doc_type": "nope"}
            )
        health = await client.get("/health")
    assert bad.status_code == 400
    assert unknown.status_code in (404, 422)
    assert health.json()["status"] == "ok"


def test_app_container_routes_to_the_remote_extractor():
    settings = Settings(_env_file=None, engine={"url": "http://extraction:8002"})
    assert configured_engine_names(settings) == ["remote"]
    assert isinstance(get_extractor("invoice", settings), RemoteExtractor)


@pytest.mark.parametrize("status", [502, 503])
async def test_gateway_errors_are_retried(status):
    calls = []

    def flaky(_: httpx2.Request) -> httpx2.Response:
        calls.append(1)
        return httpx2.Response(status)

    remote = RemoteExtractor(
        EngineServiceSettings(url="http://extraction:8002", connect_retries=1), transport=httpx2.MockTransport(flaky)
    )
    outcome = await remote.extract(request(file_bytes=make_pdf("x")))
    assert len(calls) == 2
    assert outcome.error_code == "extraction_service_unavailable"
