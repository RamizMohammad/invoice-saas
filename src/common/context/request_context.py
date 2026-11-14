"""
Per-request context, ported from the base project's RequestContext.

One mutable dict per request lives in a ContextVar. Services *mutate* that
dict rather than rebinding the ContextVar, because the request runs in a child
task: a rebind inside the route would not be visible to the middleware or the
logging filter, while an in-place mutation of the shared dict is. This is the
same rule the base README documents for `set_function_type()`.

Fields:
    request_id     correlation id, also returned as the X-Request-ID header
    tenant_id      the tenant the request acts for (set by auth, phase 1)
    function_type  which service function is running (e.g. INVOICE-EXTRACT)
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token
from typing import Any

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
            "tenant_id": None,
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

    # -- tenant -------------------------------------------------------------

    @classmethod
    def set_tenant_id(cls, tenant_id: str | None) -> None:
        cls._set("tenant_id", tenant_id)

    @classmethod
    def get_tenant_id(cls) -> str | None:
        return cls._get("tenant_id")

    # -- function type ------------------------------------------------------

    @classmethod
    def set_function_type(cls, function_type: str | None) -> None:
        cls._set("function_type", function_type)

    @classmethod
    def get_function_type(cls) -> str | None:
        return cls._get("function_type")
