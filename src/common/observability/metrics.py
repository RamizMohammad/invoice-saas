"""
Prometheus metrics, per route, per engine and per tenant.

API process:    GET /metrics (Bearer METRICS__TOKEN when set)
Worker process: its own endpoint on METRICS__WORKER_PORT (9100)

Labels are kept to bounded sets: route templates (not raw paths), engine and
doc type names, statuses. Tenant ids appear only on the two per-tenant
counters, which grow with the customer count, not with traffic.

Several uvicorn worker processes need PROMETHEUS_MULTIPROC_DIR set (the
prometheus_client multiprocess mode); one process per container, as the
deployment files run it, needs nothing.
"""

from __future__ import annotations

import time

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.types import ASGIApp, Message, Receive, Scope, Send

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)

EXTRACTIONS = Counter("extractions_total", "Finished extraction runs", ["doc_type", "engine", "status"])
EXTRACTION_SECONDS = Histogram(
    "extraction_duration_seconds",
    "Worker time per extraction run",
    ["doc_type", "engine"],
    buckets=(1, 2.5, 5, 10, 20, 30, 60, 120, 240, 480),
)
EXTRACTION_PAGES = Counter("extraction_pages_total", "Pages processed", ["doc_type", "engine"])
ENGINE_ATTEMPTS = Counter("engine_attempts_total", "Engine attempts by outcome", ["engine", "outcome"])
ENGINE_COST = Counter("engine_cost_usd_total", "Engine cost in USD", ["engine"])
TENANT_EXTRACTIONS = Counter("tenant_extractions_total", "Extraction runs per tenant", ["tenant", "status"])
TENANT_PAGES = Counter("tenant_pages_total", "Billable pages per tenant", ["tenant"])
QUOTA_REJECTIONS = Counter("quota_rejections_total", "Extractions refused for quota")
WEBHOOK_ATTEMPTS = Counter("webhook_attempts_total", "Outbound webhook attempts", ["event", "result"])
STRIPE_EVENTS = Counter("stripe_events_total", "Stripe webhook events", ["type", "outcome"])


def record_extraction(
    *,
    tenant_id: str,
    doc_type: str,
    engine: str | None,
    status: str,
    pages: int,
    seconds: float,
    cost: float,
    attempts: list[tuple[str, str]],
    billable: bool,
) -> None:
    engine = engine or "none"
    EXTRACTIONS.labels(doc_type, engine, status).inc()
    EXTRACTION_SECONDS.labels(doc_type, engine).observe(seconds)
    TENANT_EXTRACTIONS.labels(tenant_id, status).inc()
    for name, outcome in attempts:
        ENGINE_ATTEMPTS.labels(name, outcome).inc()
    if cost:
        ENGINE_COST.labels(engine).inc(cost)
    if billable and pages:
        EXTRACTION_PAGES.labels(doc_type, engine).inc(pages)
        TENANT_PAGES.labels(tenant_id).inc(pages)


def render() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST


def route_label(scope: Scope) -> str:
    """The route template, e.g. /api/invoices/{document_id}/fields: the path with its parameters put back."""
    if scope.get("route") is None:
        return "unmatched"
    params = scope.get("path_params") or {}
    segments = scope["path"].split("/")
    by_value = {str(value): name for name, value in params.items()}
    return "/".join(f"{{{by_value[s]}}}" if s in by_value else s for s in segments)


class MetricsMiddleware:
    """Pure ASGI: counts and times every HTTP request by its route template."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            label = route_label(scope)
            if label != "/metrics":
                HTTP_REQUESTS.labels(scope["method"], label, str(status)).inc()
                HTTP_LATENCY.labels(scope["method"], label).observe(time.perf_counter() - started)
