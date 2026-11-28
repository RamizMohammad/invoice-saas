"""
Central logging configuration for the application.

Call setup_logging() once at startup, before importing any module that calls
logging.getLogger(__name__). Importing this module does it automatically.

What this gives you over a bare basicConfig:

  * Every line carries the request id, tenant and function type of the
    request (or worker job) that produced it, so concurrent work can be
    untangled:

        06:50:44.311 | INFO  | invoice |
            req=6a3f21c8 tenant=t_91c2 fn=INVOICE-EXTRACT | Processing file ...

    Filter by `req=6a3f21c8` to replay one request, `tenant=` for one tenant.

  * Uvicorn's own logs go through the same formatter, so access lines and
    application lines line up instead of using two different layouts.

  * A short component column (invoice, extraction, billing, common, worker, ...)
    instead of the full dotted module path, and no file:line column — both cost
    width on every row. file and line are still on the record, so LOG_FORMAT=json
    carries them for when you do need to locate a call site.

  * Colour on a TTY for live tailing; WARNING and ERROR stand out.

  * LOG_FORMAT=json emits one JSON object per line for log aggregators, with
    request_id / tenant_id / function_type as real fields.

Environment variables
---------------------
    LOG_LEVEL        DEBUG|INFO|WARNING|ERROR         (default INFO)
    LOG_FORMAT       pretty|json                      (default pretty)
    LOG_COLOR        auto|1|0                         (default auto — TTY only)
    LOG_FILE         path to also write plain logs to (default: none)
    LOG_NOISY_LEVEL  level for chatty third-party libs (default WARNING)
    LOG_DEBUG_MODULES  comma-separated logger prefixes to force to DEBUG,
                       e.g. "src.document_types.invoice.services"
    LOG_REDACT_PII   1|0  mask GSTIN, PAN, Aadhaar, e-mail, phone and account
                     numbers in every line (default 1; src/common/security/redaction.py)
"""

import json
import logging
import logging.handlers
import os
import sys

# ----------------------------------------------------------------------
# Loggers that are chatty and almost never what you are debugging.
# Raised to LOG_NOISY_LEVEL so they cannot bury the application's own lines.
# ----------------------------------------------------------------------
NOISY_LOGGERS = (
    "pymongo",
    "motor",
    "botocore",
    "boto3",
    "s3transfer",
    "urllib3",
    "httpx",
    "httpcore",
    "google",
    "google.auth",
    "google_genai",
    "googleapiclient",
    "grpc",
    "asyncio",
    "watchfiles",
    "multipart",
    "python_multipart",
    "PIL",
    "pdfminer",
    "charset_normalizer",
)

# Uvicorn and the arq worker CLI install their own handlers; we strip them so
# records reach our root handler and get our format instead of
# "INFO:     127.0.0.1 - GET /x 404" or a second, differently formatted copy.
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "uvicorn.asgi", "fastapi", "arq")

_LEVEL_COLORS = {
    "DEBUG": "\033[38;5;245m",  # grey
    "INFO": "\033[38;5;39m",  # blue
    "WARNING": "\033[38;5;214m",  # amber
    "ERROR": "\033[38;5;203m",  # red
    "CRITICAL": "\033[1;38;5;199m",  # bold magenta
}
_DIM = "\033[38;5;245m"
_RESET = "\033[0m"

_CONFIGURED = False


# ======================================================================
# Context injection
# ======================================================================


def _component(name: str) -> str:
    """
    Collapse a dotted logger name to the flow it belongs to.

    src.document_types.invoice.extraction.pipeline -> invoice
    src.engine.extraction.engines.router           -> extraction
    src.platform.billing.service                   -> billing
    src.common.db.mongo                            -> common
    uvicorn.access                                 -> uvicorn
    """
    parts = name.split(".")
    if parts[0] == "src" and len(parts) > 2 and parts[1] in ("document_types", "engine", "platform"):
        return parts[2]
    if parts[0] == "src" and len(parts) > 1:
        return parts[1]
    return parts[0]


class ContextFilter(logging.Filter):
    """
    Attach the current request's correlation fields to every record.

    RequestContext is imported lazily: this module is imported before anything
    else in the app, and a top-level import would create a cycle.

    Both values are read from ContextVars, which async tasks inherit from the
    task that spawned them — so a line logged deep inside an extraction service
    still carries the request id set by the middleware.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.component = _component(record.name)

        request_id = None
        trace_id = None
        tenant_id = None
        function_type = None
        try:
            from src.common.context.request_context import RequestContext

            request_id = RequestContext.get_request_id()
            trace_id = RequestContext.get_trace_id()
            tenant_id = RequestContext.get_tenant_id()
            function_type = RequestContext.get_function_type()
        except Exception:
            pass

        # Short form — enough to grep with, short enough to read.
        record.request_id = request_id or ""
        record.request_ref = (request_id or "")[:8]
        record.trace_id = trace_id if trace_id and trace_id != request_id else ""
        record.tenant_id = tenant_id or ""
        record.function_type = function_type or ""

        bits = []
        if record.request_ref:
            bits.append(f"req={record.request_ref}")
        if record.trace_id:
            # A worker job: grep the API request's id to see both sides.
            bits.append(f"trace={record.trace_id[:8]}")
        if record.tenant_id:
            bits.append(f"tenant={record.tenant_id}")
        if record.function_type:
            bits.append(f"fn={record.function_type}")
        record.context = " ".join(bits)

        return True


# ======================================================================
# Formatters
# ======================================================================


class PrettyFormatter(logging.Formatter):
    """Aligned, optionally coloured, single-line-per-record console format."""

    def __init__(self, use_color: bool = False):
        super().__init__(datefmt="%Y-%m-%d %H:%M:%S")
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        timestamp = f"{self.formatTime(record, self.datefmt)}.{int(record.msecs):03d}"
        level = record.levelname
        component = getattr(record, "component", _component(record.name))
        context = getattr(record, "context", "")
        message = record.getMessage()

        if self.use_color:
            color = _LEVEL_COLORS.get(level, "")
            timestamp = f"{_DIM}{timestamp}{_RESET}"
            level_field = f"{color}{level:<7}{_RESET}"
            if context:
                context = f"{_DIM}{context}{_RESET}"
            if level in ("ERROR", "CRITICAL", "WARNING"):
                message = f"{color}{message}{_RESET}"
        else:
            level_field = f"{level:<7}"

        # file:line is deliberately not in the console line — it costs ~28
        # columns on every row. It is still carried on the record and is
        # emitted by the JSON formatter (LOG_FORMAT=json).
        parts = [timestamp, level_field, f"{component:<16}"]
        if context:
            parts.append(context)
        parts.append(message)

        line = " | ".join(parts)

        if record.exc_info:
            line = f"{line}\n{self.formatException(record.exc_info)}"
        if record.stack_info:
            line = f"{line}\n{self.formatStack(record.stack_info)}"

        return line


class JsonFormatter(logging.Formatter):
    """One JSON object per record, for log aggregators."""

    def __init__(self):
        super().__init__(datefmt="%Y-%m-%dT%H:%M:%S")

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": f"{self.formatTime(record, self.datefmt)}.{int(record.msecs):03d}Z",
            "level": record.levelname,
            "component": getattr(record, "component", _component(record.name)),
            "logger": record.name,
            "file": record.filename,
            "line": record.lineno,
            "message": record.getMessage(),
        }

        request_id = getattr(record, "request_id", "")
        if request_id:
            payload["request_id"] = request_id
        trace_id = getattr(record, "trace_id", "")
        if trace_id:
            payload["trace_id"] = trace_id
        tenant_id = getattr(record, "tenant_id", "")
        if tenant_id:
            payload["tenant_id"] = tenant_id
        function_type = getattr(record, "function_type", "")
        if function_type:
            payload["function_type"] = function_type

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)


# ======================================================================
# Setup
# ======================================================================


def _want_color() -> bool:
    setting = os.getenv("LOG_COLOR", "auto").lower()
    if setting in ("0", "false", "off", "no"):
        return False
    if setting in ("1", "true", "on", "yes"):
        return True
    # auto — colour only when writing to a terminal, never into a pipe or file
    return hasattr(sys.stderr, "isatty") and sys.stderr.isatty()


def _build_formatter(use_color: bool) -> logging.Formatter:
    if os.getenv("LOG_FORMAT", "pretty").lower() == "json":
        return JsonFormatter()
    return PrettyFormatter(use_color=use_color)


def setup_logging(force: bool = False) -> None:
    """
    Configure the root logger for the entire application.

    Idempotent — safe to call from both this module's import and main.py.
    Pass force=True to rebuild handlers (e.g. after a library reconfigures
    logging behind our back).
    """
    global _CONFIGURED
    if _CONFIGURED and not force:
        return

    level = os.getenv("LOG_LEVEL", "INFO").upper()
    noisy_level = os.getenv("LOG_NOISY_LEVEL", "WARNING").upper()

    root = logging.getLogger()
    root.setLevel(level)

    # Replace any handlers installed earlier (uvicorn, basicConfig, a library)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    context_filter = ContextFilter()
    redaction_filter = None
    from src.common.security.redaction import RedactionFilter, enabled

    if enabled():
        redaction_filter = RedactionFilter()

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(_build_formatter(_want_color()))
    console.addFilter(context_filter)
    if redaction_filter is not None:
        console.addFilter(redaction_filter)
    root.addHandler(console)

    # Optional plain-text file sink — never coloured, rotated so it cannot
    # fill the disk on a long-running container.
    log_file = os.getenv("LOG_FILE")
    if log_file:
        file_handler = logging.handlers.RotatingFileHandler(
            log_file, maxBytes=50 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        file_handler.setFormatter(_build_formatter(use_color=False))
        file_handler.addFilter(context_filter)
        if redaction_filter is not None:
            file_handler.addFilter(redaction_filter)
        root.addHandler(file_handler)

    # Fold uvicorn and arq into our format instead of their own
    for name in UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    # Quieten the libraries that are never the thing you are debugging
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(noisy_level)

    # Targeted debugging without turning the whole app to DEBUG.
    #   LOG_DEBUG_MODULES=src.document_types.invoice.services
    # A child logger's own level decides whether the record is emitted; the
    # root handler still writes it, so root can stay at INFO.
    for prefix in os.getenv("LOG_DEBUG_MODULES", "").split(","):
        prefix = prefix.strip()
        if prefix:
            logging.getLogger(prefix).setLevel(logging.DEBUG)

    # Route warnings.warn() through logging rather than stderr
    logging.captureWarnings(True)

    _CONFIGURED = True


# Automatically configure logging when this module is imported
setup_logging()
