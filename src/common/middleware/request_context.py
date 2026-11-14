"""
Pure ASGI middleware that opens a RequestContext for every HTTP request.

Written as raw ASGI rather than BaseHTTPMiddleware: it adds no extra task and
no response buffering, so the route, the logging filter and this middleware
all share the same context store.
"""

from __future__ import annotations

import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.common.context.request_context import RequestContext

REQUEST_ID_HEADER = "x-request-id"
# Accept a caller-supplied id only if it is short and safe to log.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = _header(scope, REQUEST_ID_HEADER)
        request_id = incoming if incoming and _VALID_REQUEST_ID.match(incoming) else None

        token = RequestContext.start(request_id)
        resolved_id = RequestContext.get_request_id() or ""

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.encode(), resolved_id.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            RequestContext.end(token)


def _header(scope: Scope, name: str) -> str | None:
    target = name.encode()
    for key, value in scope.get("headers", []):
        if key.lower() == target:
            return value.decode("latin-1")
    return None
