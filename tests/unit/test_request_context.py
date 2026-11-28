from __future__ import annotations

import logging

from src.common.context.request_context import RequestContext
from src.common.logging_config import ContextFilter


def test_response_carries_generated_request_id(make_client):
    with make_client() as client:
        response = client.get("/api/public/health")
    assert len(response.headers["x-request-id"]) == 32


def test_valid_incoming_request_id_is_echoed(make_client):
    with make_client() as client:
        response = client.get("/api/public/health", headers={"X-Request-ID": "client-trace-1234"})
    assert response.headers["x-request-id"] == "client-trace-1234"


def test_unsafe_incoming_request_id_is_replaced(make_client):
    with make_client() as client:
        response = client.get("/api/public/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert response.headers["x-request-id"] != "bad id\nwith newline"
    assert len(response.headers["x-request-id"]) == 32


def test_error_envelope_includes_request_id(make_client):
    with make_client() as client:
        response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["x-request-id"]


def test_mutation_is_visible_across_the_store_and_cleared_after_end():
    token = RequestContext.start("abcdef1234567890")
    try:
        RequestContext.set_tenant_id("t_42")
        RequestContext.set_function_type("INVOICE-EXTRACT")
        assert RequestContext.get_tenant_id() == "t_42"
        assert RequestContext.get_function_type() == "INVOICE-EXTRACT"
    finally:
        RequestContext.end(token)
    assert RequestContext.get_request_id() is None
    assert RequestContext.get_tenant_id() is None


def test_log_records_carry_request_tenant_and_function():
    record = logging.LogRecord("src.document_types.invoice.services.x", logging.INFO, __file__, 1, "hello", None, None)
    token = RequestContext.start("abcdef1234567890")
    try:
        RequestContext.set_tenant_id("t_42")
        RequestContext.set_function_type("INVOICE-EXTRACT")
        ContextFilter().filter(record)
    finally:
        RequestContext.end(token)

    assert record.component == "invoice"
    assert record.context == "req=abcdef12 tenant=t_42 fn=INVOICE-EXTRACT"
