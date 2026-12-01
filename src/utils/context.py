"""
Per-request context, ported from the base project's RequestContext.

One mutable dict per request lives in a ContextVar. Services *mutate* that
dict rather than rebinding the ContextVar, because the request runs in a child
task: a rebind inside the route would not be visible to the middleware or the
logging filter, while an in-place mutation of the shared dict is. This is the
same rule the base README documents for `set_function_type()`.

Fields:
    request_id     correlation id, also returned as the X-Request-ID header
    function_type  which service function is running (e.g. INVOICE-EXTRACT)
"""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar, Token
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_STORE: ContextVar[dict[str, Any] | None] = ContextVar("request_context_store", default=None)


class RequestContext:
    """Static accessors over the current request's context store."""

    @staticmethod
    def start(request_id: str | None = None) -> Token[dict[str, Any] | None]:
        """Open a fresh store for a request or job. Returns a token for `end()`."""
        rid = request_id or uuid.uuid4().hex
        store: dict[str, Any] = {
            "request_id": rid,
            # The API request a worker job started from; equal to request_id in the API itself.
            "trace_id": rid,
            "function_type": None,
        }
        return _STORE.set(store)

    @staticmethod
    def end(token: Token[dict[str, Any] | None]) -> None:
        _STORE.reset(token)

    @staticmethod
    def _store() -> dict[str, Any] | None:
        return _STORE.get()

    @classmethod
    def _set(cls, key: str, value: Any) -> None:
        store = cls._store()
        if store is not None:
            store[key] = value

    @classmethod
    def _get(cls, key: str) -> Any:
        store = cls._store()
        return store.get(key) if store is not None else None

    # -- request id ---------------------------------------------------------

    @classmethod
    def get_request_id(cls) -> str | None:
        return cls._get("request_id")

    @classmethod
    def get_trace_id(cls) -> str | None:
        return cls._get("trace_id")

    @classmethod
    def set_trace_id(cls, trace_id: str | None) -> None:
        if trace_id:
            cls._set("trace_id", trace_id)

    # -- function type ------------------------------------------------------

    @classmethod
    def set_function_type(cls, function_type: str | None) -> None:
        cls._set("function_type", function_type)

    @classmethod
    def get_function_type(cls) -> str | None:
        return cls._get("function_type")


# --------------------------------------------------------------------------
# RequestContextMiddleware: pure ASGI (no BaseHTTPMiddleware), so it adds no extra task
# or response buffering and the route, the logging filter and this middleware share one context.
# --------------------------------------------------------------------------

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
