"""GET /health for the accounts app: Postgres, Redis and the extraction service."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from src.accounts.api.deps import ResourcesDep
from src.api.health import CheckResponse, HealthResponse
from src.common.health.service import HealthService, HealthStatus

router = APIRouter()


@router.get("/health", response_model=HealthResponse, summary="Service health")
async def health(response: Response, resources: ResourcesDep) -> HealthResponse:
    service = HealthService(
        checks={
            "database": resources.database.ping,
            "redis": resources.redis_ping,
            "extraction": resources.extraction.ping,
        },
        timeout_seconds=resources.settings.app.health_check_timeout,
    )
    report = await service.run()
    if report.status is not HealthStatus.OK:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status=report.status,
        version=resources.settings.app.version,
        checks={name: CheckResponse(status=r.status, latency_ms=r.latency_ms) for name, r in report.checks.items()},
    )
