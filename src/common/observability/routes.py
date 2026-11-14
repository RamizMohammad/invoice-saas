"""GET /metrics for Prometheus. Requires `Authorization: Bearer <METRICS__TOKEN>` when a token is set."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Request, Response

from src.common.errors.exceptions import UnauthorizedError
from src.common.observability.metrics import render
from src.common.resources import get_resources

router = APIRouter()


@router.get("/metrics", include_in_schema=False)
async def metrics(request: Request) -> Response:
    token = get_resources(request).settings.metrics.token
    if token is not None:
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given.encode(), token.get_secret_value().encode()):
            raise UnauthorizedError()
    body, content_type = render()
    return Response(body, media_type=content_type)
