"""
Application error types and the JSON envelope every error response uses.

Routes and services raise AppError subclasses; the handlers below turn them
into one consistent body, carrying the request id so a response can be matched
to its log lines:

    {"error": {"code": "not_found", "message": "...", "request_id": "6a3f21c8..."}}

Extraction itself keeps the base project's semantics (HTTP 200 with
SUCCESS / PARTIAL_SUCCESS / ERROR and an error_code); these handlers cover
everything around it: auth, validation, missing resources, crashes.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.common.context.request_context import RequestContext

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code: int = 500
    code: str = "internal_error"
    message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.message
        self.details = details
        self.headers = headers
        super().__init__(self.message)


class BadRequestError(AppError):
    status_code, code, message = 400, "bad_request", "The request is invalid."


class UnauthorizedError(AppError):
    status_code, code, message = 401, "unauthorized", "Authentication is required."


class ForbiddenError(AppError):
    status_code, code, message = 403, "forbidden", "You do not have access to this resource."


class NotFoundError(AppError):
    status_code, code, message = 404, "not_found", "The resource was not found."


class ConflictError(AppError):
    status_code, code, message = 409, "conflict", "The request conflicts with the current state."


class UnprocessableError(AppError):
    status_code, code, message = 422, "validation_error", "The request failed validation."


class PayloadTooLargeError(AppError):
    status_code, code, message = 413, "payload_too_large", "The uploaded file is too large."


class RateLimitedError(AppError):
    status_code, code, message = 429, "rate_limited", "Too many requests."


class ServiceUnavailableError(AppError):
    status_code, code, message = 503, "service_unavailable", "A dependency is unavailable."


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message, "request_id": RequestContext.get_request_id()}
    if details is not None:
        error["details"] = details
    return {"error": error}


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    if exc.status_code >= 500:
        logger.error("%s | error_code=%s", exc.message, exc.code, exc_info=exc)
    else:
        logger.info("Request rejected | status=%d error_code=%s | %s", exc.status_code, exc.code, exc.message)
    return JSONResponse(
        error_body(exc.code, exc.message, exc.details), status_code=exc.status_code, headers=exc.headers
    )


async def _validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    details = [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg"), "type": err.get("type")} for err in exc.errors()
    ]
    return JSONResponse(error_body("validation_error", "The request failed validation.", details), status_code=422)


async def _http_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return JSONResponse(
        error_body(code, str(exc.detail)), status_code=exc.status_code, headers=getattr(exc, "headers", None)
    )


async def _unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "Unhandled exception | error_code=internal_error | exception_type=%s",
        type(exc).__qualname__,
        exc_info=exc,
    )
    return JSONResponse(error_body(AppError.code, AppError.message), status_code=500)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(Exception, _unhandled_error_handler)
