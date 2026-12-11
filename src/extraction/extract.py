"""
Invoice extraction.

    file ──► light-ocr + rules (src/extraction/rules/)   no AI call
             └─ fails? ──► Gemini                        three prompts, in parallel
         ──► QR scan + PDF signature check        in parallel with the model
         ──► utils/fix_invoice.py               QR corrections, GSTIN repair, dates, confidence

The three prompts (src/extraction/prompts/invoice.py), each with its JSON
schema (src/extraction/schemas/invoice.py):

  invoice  INVOICE_PROMPT          header, totals, charges   hard fail
  fs       BULK_FS_INVOICE_PROMPT  parties, flags, GST, signature   soft fail
  items    ITEM_EXTRACTION_PROMPT  line items as printed     soft fail, JSON repair

A hard fail means the model failed, and Gemini runs instead (when it is
configured). A soft fail leaves that block empty and the result is
PARTIAL_SUCCESS. A document error never raises out of extract(); only
cancellation does.
"""

from __future__ import annotations

import asyncio
import gc
import json
import logging
import time
from datetime import datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from src.common.config import Settings
from src.extraction.errors import classify_exception
from src.extraction.gemini import CostCalculator, GeminiClient, gcp_labels, schema_to_prompt_string
from src.extraction.models.outcome import (
    EngineAttempt,
    EngineCall,
    EngineOutput,
    EngineRequest,
    ExtractionOutcome,
    ExtractionStatus,
    IncompleteRead,
    Usage,
    Warning,
)
from src.extraction.prompts.invoice import (
    BULK_FS_INVOICE_PROMPT,
    INVOICE_PROMPT,
    ITEM_EXTRACTION_PROMPT,
    excluded_pan_rules,
)
from src.extraction.schemas.invoice import (
    fs_invoice_response_schema,
    invoice_response_schema,
    item_response_schema,
)
from src.extraction.utils.fix_invoice import post_process
from src.extraction.utils.qr import FileProcessor
from src.extraction.utils.signature import has_pdf_digital_signature

logger = logging.getLogger(__name__)

# Reference date for DD/MM vs MM/DD decisions: today in India, where these invoices are issued.
_REFERENCE_TZ = ZoneInfo("Asia/Kolkata")


# --------------------------------------------------------------------------
# One engine = the three invoice prompts sent to one model (ours or Gemini)
# --------------------------------------------------------------------------


class JsonModel(Protocol):
    """A model that answers a prompt with JSON: GeminiClient (src/extraction/gemini.py)."""

    model: str

    def generate_json(
        self,
        *,
        file_bytes: bytes,
        mime_type: str,
        prompt: str,
        response_schema: dict,
        max_output_tokens: int,
        context: str,
        labels: dict,
        repair: bool = False,
    ) -> Any: ...


class Engine(Protocol):
    name: str

    async def extract(self, request: EngineRequest) -> EngineOutput: ...


class InvoiceEngine:
    def __init__(
        self,
        name: str,
        client: JsonModel,
        *,
        cost: Any | None = None,
        labels: dict[str, str] | None = None,
    ) -> None:
        self.name = name
        self._client = client
        self._cost = cost  # Gemini's CostCalculator; our model costs nothing per call
        self._labels = labels or {}
        self._item_prompt = ITEM_EXTRACTION_PROMPT.replace(
            "SCHEMA_PLACEHOLDER", schema_to_prompt_string(item_response_schema)
        )

    @staticmethod
    def _current_date() -> str:
        return datetime.now(_REFERENCE_TZ).strftime("%Y-%m-%d")

    def invoice_prompt(self, excluded_pans: list[str]) -> str:
        return INVOICE_PROMPT.format(
            current_date=self._current_date(), excluded_pan_rules=excluded_pan_rules(excluded_pans)
        )

    def fs_prompt(self) -> str:
        return BULK_FS_INVOICE_PROMPT.format(current_date=self._current_date())

    async def _call(
        self, request: EngineRequest, *, context: str, prompt: str, schema: dict, max_tokens: int, repair: bool
    ) -> Any:
        return await asyncio.to_thread(
            self._client.generate_json,
            file_bytes=request.file_bytes,
            mime_type=request.mime_type,
            prompt=prompt,
            response_schema=schema,
            max_output_tokens=max_tokens,
            context=context,
            labels=self._labels,
            repair=repair,
        )

    async def extract(self, request: EngineRequest) -> EngineOutput:
        excluded = [str(pan).upper() for pan in request.options.get("excluded_pans") or []]
        invoice_task = asyncio.create_task(
            self._call(
                request,
                context="bulk_invoice_data",
                prompt=self.invoice_prompt(excluded),
                schema=invoice_response_schema,
                max_tokens=8192,
                repair=False,
            )
        )
        fs_task = asyncio.create_task(
            self._call(
                request,
                context="bulk_fs_data",
                prompt=self.fs_prompt(),
                schema=fs_invoice_response_schema,
                max_tokens=8192,
                repair=False,
            )
        )
        item_task = asyncio.create_task(
            self._call(
                request,
                context="bulk_invoice_items",
                prompt=self._item_prompt,
                schema=item_response_schema,
                max_tokens=65535,
                repair=True,
            )
        )

        errors: dict[str, str] = {}
        try:
            invoice_result = await invoice_task  # hard fail: the exception propagates
        except BaseException:
            for task in (fs_task, item_task):
                task.cancel()
            await asyncio.gather(fs_task, item_task, return_exceptions=True)
            raise

        item_result = await self._soft(item_task, "items", errors)
        fs_result = await self._soft(fs_task, "fs", errors)
        return self._combine(
            {
                "invoice": ("bulk_invoice_extraction", invoice_result),
                "items": ("bulk_item_extraction", item_result),
                "fs": ("bulk_fs_extraction", fs_result),
            },
            errors,
        )

    async def _soft(self, task: asyncio.Task, block: str, errors: dict[str, str]) -> Any:
        try:
            return await task
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _, error_code, debug_detail = classify_exception(exc)
            reason = "a JSON parse error in the AI response" if isinstance(exc, json.JSONDecodeError) else "an error"
            logger.error(
                "[%s] %s extraction failed, skipping | error_code=%s | exception_type=%s | detail=%s",
                self.name,
                block,
                error_code,
                type(exc).__qualname__,
                debug_detail,
                exc_info=True,
            )
            errors[block] = f"{'Item-level' if block == 'items' else 'FS'} extraction skipped due to {reason}. " + (
                f"[error_code={error_code}]"
            )
            return None

    def _combine(self, blocks: dict[str, tuple[str, Any]], errors: dict[str, str]) -> EngineOutput:
        data: dict[str, dict | None] = {}
        calls: list[EngineCall] = []
        for block_name, (call_name, result) in blocks.items():
            if result is None:
                data[block_name] = None
                continue
            data[block_name] = result.data
            calls.append(EngineCall(call_name, result.input_tokens, result.output_tokens, result.cached_tokens))

        output = EngineOutput(
            engine=self.name, model_version=self._client.model, blocks=data, errors=errors, calls=calls
        )
        if self._cost is not None:
            output.cost_usd = self._cost.calculate_cost(output.input_tokens, output.output_tokens)["total_cost_usd"]
        logger.info(
            "[%s] Combined %d call(s) - input: %d, output: %d, cached: %d, soft_failures: %s | cost=$%.6f",
            self.name,
            len(calls),
            output.input_tokens,
            output.output_tokens,
            output.cached_tokens,
            list(errors) or "none",
            output.cost_usd,
        )
        return output


# --------------------------------------------------------------------------
# The extractor: our model first, Gemini when it is down
# --------------------------------------------------------------------------


class InvoiceExtractor:
    doc_type = "invoice"

    def __init__(self, engines: list[Engine], qr: FileProcessor, *, default_confidence: float) -> None:
        self._engines = engines
        self._qr = qr
        self._default_confidence = default_confidence

    @property
    def engine_names(self) -> list[str]:
        return [engine.name for engine in self._engines]

    async def extract(self, request: EngineRequest) -> ExtractionOutcome:
        usage = Usage(pages=request.page_count)
        attempts: list[EngineAttempt] = []
        try:
            (engine_output, last_error, missing), qr_results = await asyncio.gather(
                self._run_engines(request, attempts),
                asyncio.to_thread(self._scan_qr, request.file_bytes, request.mime_type),
            )
            if engine_output is None:
                if last_error is None:
                    return _error(usage, attempts, "no_engine_configured", "No extraction engine is configured.", "")
                raise last_error

            is_digital_signed = has_pdf_digital_signature(request.file_bytes, request.mime_type)
            _fill_usage(usage, engine_output)
            outcome = post_process(
                engine_output,
                qr_results,
                is_digital_signed,
                default_confidence=self._default_confidence,
                products=request.options.get("products"),
            )
            outcome.usage = usage
            outcome.attempts = attempts
            if missing:
                _mark_partial(outcome, missing)
            return outcome

        except asyncio.CancelledError:
            logger.warning("Invoice extraction task was cancelled.")
            raise
        except Exception as exc:
            user_message, error_code, debug_detail = classify_exception(exc)
            logger.error(
                "Invoice extraction failed | error_code=%s | exception_type=%s | detail=%s",
                error_code,
                type(exc).__qualname__,
                debug_detail,
            )
            return _error(usage, attempts, error_code, user_message, debug_detail)
        finally:
            gc.collect()

    async def _run_engines(
        self, request: EngineRequest, attempts: list[EngineAttempt]
    ) -> tuple[EngineOutput | None, BaseException | None, list[str]]:
        """
        Try each engine in order; the first that reads everything wins. If none does, the
        first partial read (an engine that missed required fields) is returned with what it
        missed, so the document comes back PARTIAL_SUCCESS instead of failing.
        """
        last_error: BaseException | None = None
        partial: IncompleteRead | None = None
        for engine in self._engines:
            started = time.monotonic()
            try:
                output = await engine.extract(request)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = exc
                if isinstance(exc, IncompleteRead) and partial is None:
                    partial = exc
                _, error_code, detail = classify_exception(exc)
                outcome = "timeout" if isinstance(exc, TimeoutError) else "error"
                attempts.append(EngineAttempt(engine.name, outcome, _ms(started), error_code, detail[:500]))
                logger.warning("Engine failed, trying the next | engine=%s | error_code=%s", engine.name, error_code)
                continue
            attempts.append(EngineAttempt(engine.name, "ok", _ms(started)))
            return output, None, []
        if partial is not None:
            logger.info("No engine read every field; returning the partial read | missing=%s", partial.missing)
            return partial.partial, None, partial.missing
        return None, last_error, []

    def _scan_qr(self, file_bytes: bytes, mime_type: str) -> list[dict[str, Any]]:
        # QR is an enrichment: a decoder crash must not fail the document.
        try:
            return self._qr.process_bytes(file_bytes, mime_type)
        except Exception:
            logger.warning("QR scan failed, continuing without QR data", exc_info=True)
            return []


_UNVERIFIED_CONFIDENCE = 0.3
_MISSING_LABELS = {
    "invoice_number": "invoice number",
    "invoice_total": "invoice total",
    "supplier_gstin": "supplier GSTIN",
    "line_items": "line items",
}


def _mark_partial(outcome: ExtractionOutcome, missing: list[str]) -> None:
    """A partial read: say what was not found, and send the rest to review."""
    absent = [_MISSING_LABELS[name] for name in missing if name in _MISSING_LABELS]
    if absent:
        outcome.warnings.append(
            Warning("fields_not_found", f"Not found on the document: {', '.join(absent)}. Fill these in before use.")
        )
    if "line_items_consistent" in missing:
        # Keep the rows, but send every value in them to review.
        for row in outcome.line_items:
            for cell in row.values():
                cell.confidence = min(cell.confidence, _UNVERIFIED_CONFIDENCE)
        outcome.warnings.append(
            Warning(
                "line_items_unverified",
                "The line items add up to more than the invoice total. Check each row against the document.",
            )
        )
    outcome.status = ExtractionStatus.PARTIAL_SUCCESS
    outcome.message = "Some fields could not be read; check the warnings and the fields marked for review"


def build_invoice_extractor(settings: Settings) -> InvoiceExtractor:
    engines: list[Engine] = []
    if settings.lightocr.enabled:
        from src.extraction.rules.engine import LightOcrRulesEngine

        engines.append(LightOcrRulesEngine(settings.lightocr))
    if settings.gemini.enabled:
        labels = gcp_labels(application=settings.app.name, environment=settings.app.environment, caller_app="invoice")
        engines.append(
            InvoiceEngine("gemini", GeminiClient(settings.gemini), cost=CostCalculator(settings.gemini), labels=labels)
        )
    return InvoiceExtractor(
        engines,
        FileProcessor(pdf_dpi=settings.extraction.qr_pdf_dpi, max_pages=settings.extraction.qr_max_pages),
        default_confidence=settings.extraction.default_confidence,
    )


def _error(
    usage: Usage, attempts: list[EngineAttempt], error_code: str, message: str, detail: str
) -> ExtractionOutcome:
    return ExtractionOutcome(
        status=ExtractionStatus.ERROR,
        message="Extraction failed",
        usage=usage,
        attempts=attempts,
        error_code=error_code,
        error_message=message,
        error_detail=detail[:2000],
    )


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _fill_usage(usage: Usage, output: EngineOutput) -> None:
    usage.engine = output.engine
    usage.calls = [
        {
            "call_name": call.name,
            "input_tokens": call.input_tokens,
            "output_tokens": call.output_tokens,
            "cached_tokens": call.cached_tokens,
        }
        for call in output.calls
    ]
    usage.input_tokens = output.input_tokens
    usage.output_tokens = output.output_tokens
    usage.cached_tokens = output.cached_tokens
    usage.cost_usd = output.cost_usd
