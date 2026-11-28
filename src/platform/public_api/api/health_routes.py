"""GET /api/public/health — unauthenticated service health."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from src.common.health.service import HealthService, HealthStatus
from src.common.resources import Resources, get_resources

router = APIRouter()


class CheckResponse(BaseModel):
    status: HealthStatus
    latency_ms: float


class HealthResponse(BaseModel):
    status: HealthStatus
    version: str
    checks: dict[str, CheckResponse]


def get_health_service(resources: Annotated[Resources, Depends(get_resources)]) -> HealthService:
    return HealthService(
        checks={
            "mongo": resources.mongo.ping,
            "queue": resources.queue.ping,
            "storage": resources.storage.ping,
        },
        timeout_seconds=resources.settings.app.health_check_timeout,
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "One or more dependencies are down"}},
    summary="Service health",
)
async def health(
    response: Response,
    service: Annotated[HealthService, Depends(get_health_service)],
    resources: Annotated[Resources, Depends(get_resources)],
) -> HealthResponse:
    report = await service.run()
    if report.status is not HealthStatus.OK:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status=report.status,
        version=resources.settings.app.version,
        checks={
            name: CheckResponse(status=result.status, latency_ms=result.latency_ms)
            for name, result in report.checks.items()
        },
    )
