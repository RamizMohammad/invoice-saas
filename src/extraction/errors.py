"""
Error catalogue for the extraction pipeline, ported from the base project's
error_handler.py.

`classify_exception(exc)` returns (user_message, error_code, debug_detail).
It walks the exception's MRO, so subclasses of catalogued types match too.
Order matters: json.JSONDecodeError must come before ValueError.

Changes from the base:
  * google-genai raises one APIError family with an HTTP `code`; it is mapped
    by that code to the same gemini_* error codes the base used.
  * Database entries name the drivers this platform uses (SQLAlchemy, redis).
  * An exception may carry its own `error_code` / `user_message`
    (EngineError does), which wins over the catalogue.
  * debug_detail is for logs and the stored extraction record only. API
    responses carry user_message and error_code, never the raw detail, since
    it can name internal hosts or contain parts of a document.
"""

from __future__ import annotations

from typing import NamedTuple


class ErrorEntry(NamedTuple):
    user_message: str
    error_code: str


CATALOGUE: dict[str, ErrorEntry] = {
    # --- Network / connectivity ------------------------------------------
    "httpx2.ConnectError": ErrorEntry(
        "Could not reach an external service. Check network connectivity.", "network_unreachable"
    ),
    "httpx2.TimeoutException": ErrorEntry(
        "An external service timed out. It may be temporarily unavailable.", "network_timeout"
    ),
    "asyncio.TimeoutError": ErrorEntry(
        "An internal operation timed out. Try again or reduce file size.", "async_timeout"
    ),
    "TimeoutError": ErrorEntry("An operation timed out. Try again or reduce file size.", "timeout"),
    # --- Google / Gemini API (legacy google-api-core names, kept from the base) --
    "google.api_core.exceptions.ResourceExhausted": ErrorEntry(
        "Gemini API quota exceeded. Please wait and retry.", "gemini_quota_exceeded"
    ),
    "google.api_core.exceptions.InvalidArgument": ErrorEntry(
        "Invalid input sent to Gemini. Check the file format and size.", "gemini_invalid_input"
    ),
    "google.api_core.exceptions.PermissionDenied": ErrorEntry(
        "Gemini API key is missing or does not have the required permissions.", "gemini_auth_error"
    ),
    "google.api_core.exceptions.ServiceUnavailable": ErrorEntry(
        "Gemini service is temporarily unavailable. Try again shortly.", "gemini_unavailable"
    ),
    "google.api_core.exceptions.DeadlineExceeded": ErrorEntry(
        "Gemini request deadline exceeded. The file may be too large.", "gemini_deadline_exceeded"
    ),
    # --- File handling ----------------------------------------------------
    "UnicodeDecodeError": ErrorEntry(
        "The uploaded file could not be decoded. Ensure it is a valid PDF or image.", "file_decode_error"
    ),
    "FileNotFoundError": ErrorEntry("A required file could not be found on the server.", "file_not_found"),
    "PermissionError": ErrorEntry("The server lacks permission to read the uploaded file.", "file_permission_denied"),
    # --- Data / parsing (JSONDecodeError before ValueError) ---------------
    "json.decoder.JSONDecodeError": ErrorEntry(
        "Failed to parse the AI response as JSON. The output may be malformed or truncated.", "json_parse_error"
    ),
    "json.JSONDecodeError": ErrorEntry(
        "Failed to parse the AI response as JSON. The output may be malformed or truncated.", "json_parse_error"
    ),
    "KeyError": ErrorEntry("A required field was missing from extracted data.", "data_missing_field"),
    "ValueError": ErrorEntry("An unexpected value was encountered during processing.", "data_value_error"),
    "TypeError": ErrorEntry("A type mismatch occurred during data processing.", "data_type_error"),
    "AttributeError": ErrorEntry("An attribute was accessed on None or wrong type.", "internal_state_error"),
    # --- Database / queue -------------------------------------------------
    "sqlalchemy.exc.OperationalError": ErrorEntry(
        "Database connection was lost. Please try again.", "db_connection_lost"
    ),
    "sqlalchemy.exc.IntegrityError": ErrorEntry(
        "A duplicate record was detected in the database.", "db_duplicate_record"
    ),
    "sqlalchemy.exc.SQLAlchemyError": ErrorEntry("Database operation failed.", "db_operational_error"),
    "redis.exceptions.ConnectionError": ErrorEntry("The job queue is unreachable.", "queue_unavailable"),
}

FALLBACK = ErrorEntry("An unexpected error occurred while processing the document.", "unknown_error")

_GENAI_BY_STATUS: dict[int, ErrorEntry] = {
    429: CATALOGUE["google.api_core.exceptions.ResourceExhausted"],
    400: CATALOGUE["google.api_core.exceptions.InvalidArgument"],
    401: CATALOGUE["google.api_core.exceptions.PermissionDenied"],
    403: CATALOGUE["google.api_core.exceptions.PermissionDenied"],
    504: CATALOGUE["google.api_core.exceptions.DeadlineExceeded"],
}


def _genai_entry(exc: Exception) -> ErrorEntry | None:
    if not type(exc).__module__.startswith("google.genai"):
        return None
    status = getattr(exc, "code", None)
    if not isinstance(status, int):
        return None
    if status in _GENAI_BY_STATUS:
        return _GENAI_BY_STATUS[status]
    if status >= 500:
        return CATALOGUE["google.api_core.exceptions.ServiceUnavailable"]
    return None


def classify_exception(exc: BaseException) -> tuple[str, str, str]:
    own_code = getattr(exc, "error_code", None)
    if isinstance(own_code, str):
        return getattr(exc, "user_message", None) or str(exc), own_code, str(exc)

    if isinstance(exc, Exception) and (entry := _genai_entry(exc)) is not None:
        return entry.user_message, entry.error_code, str(exc)

    for klass in type(exc).__mro__:
        for key in (f"{klass.__module__}.{klass.__qualname__}", klass.__qualname__):
            if key in CATALOGUE:
                entry = CATALOGUE[key]
                return entry.user_message, entry.error_code, str(exc)

    return FALLBACK.user_message, FALLBACK.error_code, str(exc)
