"""The /v1 API as a client sees it: the API key, idempotency and the OpenAPI document."""

from __future__ import annotations

from pydantic import SecretStr

from src.common.config.settings import ApiSettings
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import create, engines

KEY = "k" * 40


def test_api_key_is_required_when_set(make_api):
    api = make_api(api=ApiSettings(key=SecretStr(KEY)))
    with engines(FakeEngine("gemini")):
        assert create(api, make_pdf("Tax Invoice")).status_code == 401
        assert create(api, make_pdf("Tax Invoice"), headers={"X-API-Key": "wrong"}).status_code == 401
        created = create(api, make_pdf("Tax Invoice"), headers={"X-API-Key": KEY})
    assert created.status_code == 202, created.text
    unauthorized = api.get(f"/v1/extractions/{created.json()['id']}")
    assert unauthorized.status_code == 401 and unauthorized.json()["error"]["code"] == "unauthorized"
    assert api.get(f"/v1/extractions/{created.json()['id']}", headers={"X-API-Key": KEY}).status_code == 200
    assert api.get("/v1/doc-types").status_code == 401
    # Health stays open for load balancers.
    assert api.get("/health").status_code == 200


def test_no_key_configured_lets_calls_through(api):
    assert api.get("/v1/doc-types").status_code == 200
    assert api.get("/v1/extractions").status_code == 200


def test_idempotency_key(api):
    pdf = make_pdf("A")
    with engines(FakeEngine("gemini")):
        first = create(api, pdf, headers={"Idempotency-Key": "order-1"})
        replay = create(api, pdf, headers={"Idempotency-Key": "order-1"})
        reused = create(api, make_pdf("B"), headers={"Idempotency-Key": "order-1"})
    assert first.status_code == 202
    assert replay.status_code == 202 and replay.headers["Idempotent-Replayed"] == "true"
    assert replay.json() == first.json()
    assert reused.status_code == 422 and reused.json()["error"]["code"] == "idempotency_key_reused"


def test_openapi_lists_only_the_extraction_api(api):
    spec = api.get("/openapi.json").json()
    assert set(spec["paths"]) == {
        "/health",
        "/v1/doc-types",
        "/v1/extractions",
        "/v1/extractions/{extraction_id}",
        "/v1/extractions/{extraction_id}/fields",
        "/v1/extractions/{extraction_id}/export",
    }
    assert api.get("/docs").status_code == 200
