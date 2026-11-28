"""
Extraction for schema-driven document types (bank statements, payment
advice, ...). The invoice keeps its own pipeline (QR, signature, three
calls); every other type is described by a result model, a prompt and an
optional post-processing hook, and runs through this one class:

  1  format layer      spreadsheets to text (formats.py)
  2  engine router     in-house first, Gemini fallback, same as invoices
  3  coercion          raw JSON to the model's types ("1,20,000.00 Cr" -> 120000.0)
  4  India rules       dates to YYYY-MM-DD; any *gstin field upper-cased and
                       its check character repaired
  5  type hook         e.g. a bank statement reconciles its balances
  6  confidence        same rules as invoices, plus the hook's caps

Status: SUCCESS, PARTIAL_SUCCESS when the engine flagged a section or the
input was cut, ERROR with an error_code when nothing came back.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError

from src.common.config.settings import Settings
from src.common.errors.classify import classify_exception
from src.common.india.dates import normalize_date
from src.common.india.gstin import fix_gstin_checksum, is_valid_gstin
from src.common.llm.gemini import CostCalculator, GeminiClient, schema_to_prompt_string
from src.engine.extraction.engines.base import EngineOutput, EngineRequest
from src.engine.extraction.engines.canned import CannedEngine
from src.engine.extraction.engines.inhouse import InHouseEngine
from src.engine.extraction.engines.router import AllEnginesFailedError, EngineRouter, EngineSlot
from src.engine.extraction.generic.engine import GeminiSchemaEngine
from src.engine.extraction.generic.formats import to_engine_input
from src.engine.extraction.generic.schema import coerce, gemini_schema
from src.engine.extraction.models.outcome import (
    ExtractionOutcome,
    ExtractionStatus,
    FieldSource,
    FieldValue,
    Usage,
    Warning,
)

logger = logging.getLogger(__name__)

_PAN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REFERENCE_TZ = ZoneInfo("Asia/Kolkata")


def is_date_field(name: str) -> bool:
    return (
        name == "date"
        or name.endswith("_date")
        or name.startswith("date_")
        or name.endswith("_from")
        or name.endswith("_to")
    )


@dataclass
class PostProcess:
    """What a type's hook adds: warnings, and confidence caps by field path (e.g. "closing_balance")."""

    warnings: list[Warning] = field(default_factory=list)
    caps: dict[str, float] = field(default_factory=dict)


Hook = Callable[[dict[str, Any]], PostProcess]


def _score(path: str, value: Any, source: FieldSource, reported: float | None, default: float, cap: float | None):
    if value is None or value == "":
        return 0.0
    if source is FieldSource.DERIVED:
        return 1.0
    confidence = reported if reported is not None else default
    leaf = path.rsplit(".", 1)[-1]
    if leaf.endswith("gstin") and isinstance(value, str):
        if not is_valid_gstin(value):
            confidence = min(confidence, 0.40)
        elif source is FieldSource.CHECKSUM:
            confidence = min(confidence, 0.75)
    elif leaf.endswith("pan") and isinstance(value, str) and not _PAN.match(value):
        confidence = min(confidence, 0.40)
    elif is_date_field(leaf) and isinstance(value, str) and not _ISO_DATE.match(value):
        confidence = min(confidence, 0.30)
    if cap is not None:
        confidence = min(confidence, cap)
    return round(confidence, 4)


class SchemaExtractor:
    def __init__(
        self,
        *,
        doc_type: str,
        router: EngineRouter,
        result_model: type[BaseModel],
        line_items_key: str,
        default_confidence: float,
        hook: Hook | None = None,
    ) -> None:
        self.doc_type = doc_type
        self._router = router
        self._model = result_model
        self._key = line_items_key
        self._default = default_confidence
        self._hook = hook

    @property
    def engine_names(self) -> list[str]:
        return self._router.engine_names

    async def extract(self, request: EngineRequest) -> ExtractionOutcome:
        usage = Usage(pages=request.page_count)
        attempts: list = []
        try:
            converted = await asyncio.to_thread(to_engine_input, request.file_bytes, request.mime_type)
            engine_request = dataclasses.replace(request, file_bytes=converted.data, mime_type=converted.mime_type)
            output, attempts = await self._router.run(engine_request)
            _fill_usage(usage, output)
            outcome = self._post_process(output, truncated=converted.truncated)
            outcome.usage, outcome.attempts = usage, attempts
            return outcome
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if isinstance(exc, AllEnginesFailedError):
                attempts = exc.attempts
            user_message, error_code, detail = classify_exception(exc)
            logger.error(
                "%s extraction failed | error_code=%s | exception_type=%s | detail=%s",
                self.doc_type,
                error_code,
                type(exc).__qualname__,
                detail,
                exc_info=not isinstance(exc, AllEnginesFailedError),
            )
            return ExtractionOutcome(
                status=ExtractionStatus.ERROR,
                message="Extraction failed",
                usage=usage,
                attempts=attempts,
                error_code=error_code,
                error_message=user_message,
                error_detail=detail[:2000],
            )

    def _post_process(self, output: EngineOutput, *, truncated: bool) -> ExtractionOutcome:
        block = output.blocks.get(self.doc_type)
        if not block:
            return ExtractionOutcome(
                status=ExtractionStatus.ERROR,
                message="Extraction failed",
                usage=Usage(pages=0),
                engine=output.engine,
                model_version=output.model_version,
                error_code="engine_empty_result",
                error_message="The extraction engine returned no data.",
            )
        data = coerce(self._model, block)
        sources: dict[str, FieldSource] = {}
        _india_rules(data, "", sources)
        post = self._hook(data) if self._hook else PostProcess()
        try:
            result = self._model.model_validate(data).model_dump(mode="json")
        except ValidationError as exc:  # coerce() should prevent this; treat as an unreadable answer
            raise ValueError(f"engine result does not fit the {self.doc_type} model: {exc}") from exc

        warnings = [Warning(f"{name}_extraction_failed", message) for name, message in output.errors.items()]
        if truncated:
            warnings.append(Warning("input_truncated", "The spreadsheet was too long; only the first rows were read."))
        warnings += post.warnings
        partial = bool(output.errors) or truncated
        fields, items = self._flatten(result, sources, output.confidence, post.caps)
        return ExtractionOutcome(
            status=ExtractionStatus.PARTIAL_SUCCESS if partial else ExtractionStatus.SUCCESS,
            message="Some sections could not be extracted" if partial else "Data extracted successfully",
            usage=Usage(pages=0),
            engine=output.engine,
            model_version=output.model_version,
            result=result,
            fields=fields,
            line_items=items,
            warnings=warnings,
        )

    def _flatten(
        self,
        result: dict[str, Any],
        sources: dict[str, FieldSource],
        reported: dict[str, float],
        caps: dict[str, float],
    ) -> tuple[dict[str, FieldValue], list[dict[str, FieldValue]]]:
        def value(path: str, node: Any) -> FieldValue:
            source = sources.get(path, FieldSource.MODEL)
            confidence = _score(path, node, source, reported.get(path), self._default, caps.get(path))
            return FieldValue(value=node, confidence=confidence, source=source)

        fields: dict[str, FieldValue] = {}

        def walk(node: Any, prefix: str) -> None:
            if isinstance(node, dict):
                for key, child in node.items():
                    walk(child, f"{prefix}.{key}" if prefix else key)
            else:
                fields[prefix] = value(prefix, node)

        for key, node in result.items():
            if key != self._key:
                walk(node, key)
        items = [
            {name: value(f"{self._key}.{i}.{name}", cell) for name, cell in row.items()}
            for i, row in enumerate(result.get(self._key) or [])
        ]
        return fields, items


def _india_rules(node: Any, prefix: str, sources: dict[str, FieldSource]) -> None:
    """Dates to YYYY-MM-DD and GSTIN check characters repaired, anywhere in the result."""
    if isinstance(node, list):
        for index, row in enumerate(node):
            _india_rules(row, f"{prefix}.{index}", sources)
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict | list):
            _india_rules(value, path, sources)
        elif isinstance(value, str) and is_date_field(key):
            node[key] = normalize_date(value) or value
        elif isinstance(value, str) and key.endswith("gstin"):
            gstin = value.upper().replace(" ", "")
            if len(gstin) == 15:
                fixed, changed = fix_gstin_checksum(gstin)
                if changed:
                    sources[path] = FieldSource.CHECKSUM
                    gstin = fixed
            node[key] = gstin


def _fill_usage(usage: Usage, output: EngineOutput) -> None:
    usage.engine = output.engine
    usage.calls = [
        {"call_name": c.name, "input_tokens": c.input_tokens, "output_tokens": c.output_tokens} for c in output.calls
    ]
    usage.input_tokens = output.input_tokens
    usage.output_tokens = output.output_tokens
    usage.cached_tokens = output.cached_tokens
    usage.cost_usd = output.cost_usd


GENERIC_PREAMBLE = """You are a precise document data extractor for Indian business documents.
Today's date is {current_date} (India). Use it only to resolve two-digit years and DD/MM vs MM/DD:
Indian documents write dates day first.

Rules:
- Extract only what is printed. Never guess or compute a value that is not on the document.
- Use null for anything not present. Do not write "Not Found" or empty placeholders.
- Amounts are plain numbers without currency symbols or thousands separators (1,20,000.50 -> 120000.50).
- Dates are YYYY-MM-DD.
- GSTINs are 15 characters, upper case; PANs are 10 characters.
- If the input is spreadsheet text, each "## Sheet" block is one sheet and columns are tab separated.

{instructions}

Return JSON matching this schema:
{schema}
"""


def build_schema_extractor_factory(
    *,
    doc_type: str,
    result_model: type[BaseModel],
    line_items_key: str,
    instructions: str,
    hook: Hook | None = None,
) -> Callable[[Settings], SchemaExtractor]:
    """ExtractorFactory for a schema-driven type: in-house and Gemini slots in EXTRACTION__ENGINE_ORDER."""
    response_schema = gemini_schema(result_model)
    schema_text = schema_to_prompt_string(response_schema)

    def prompt(_: EngineRequest) -> str:
        return GENERIC_PREAMBLE.format(
            current_date=datetime.now(_REFERENCE_TZ).strftime("%Y-%m-%d"),
            instructions=instructions.strip(),
            schema=schema_text,
        )

    def factory(settings: Settings) -> SchemaExtractor:
        slots: list[EngineSlot] = []
        for name in settings.extraction.engine_order:
            if name == "inhouse" and settings.inhouse.enabled:
                slots.append(
                    EngineSlot(
                        InHouseEngine(settings.inhouse),
                        timeout_seconds=settings.inhouse.timeout_seconds,
                        min_confidence=settings.inhouse.min_confidence,
                    )
                )
            elif name == "gemini" and settings.gemini.enabled:
                engine = GeminiSchemaEngine(
                    GeminiClient(settings.gemini),
                    CostCalculator(settings.gemini),
                    doc_type=doc_type,
                    prompt=prompt,
                    response_schema=response_schema,
                    application=settings.app.name,
                    environment=settings.app.environment,
                )
                slots.append(EngineSlot(engine, timeout_seconds=settings.gemini.timeout_seconds))
            elif name == "loadtest" and not settings.app.is_production:
                delay = settings.extraction.loadtest_delay_seconds
                slots.append(EngineSlot(CannedEngine(delay), timeout_seconds=60))
        return SchemaExtractor(
            doc_type=doc_type,
            router=EngineRouter(slots),
            result_model=result_model,
            line_items_key=line_items_key,
            default_confidence=settings.extraction.default_confidence,
            hook=hook,
        )

    factory.prompt = prompt  # type: ignore[attr-defined]  # exposed for tests and prompt review
    return factory
