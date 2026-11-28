"""
Gemini engine for invoices, ported from the base project's BulkGeminiService.extract_bulk_invoice.

Three calls run concurrently, each in its own thread (the SDK call is sync):
  invoice  INVOICE_PROMPT          + invoice_response_schema   8192 tokens  hard fail
  fs       BULK_FS_INVOICE_PROMPT  + fs_invoice_response_schema 8192 tokens soft fail
  items    ITEM_EXTRACTION_PROMPT  + item_response_schema      65535 tokens soft fail, JSON repair
A hard fail raises; a soft fail leaves the block None with the reason in
`errors`, and the pipeline returns PARTIAL_SUCCESS. Unlike the base, the item
call always runs: it no longer waits on a PO lookup.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from src.common.config.settings import Environment
from src.common.errors.classify import classify_exception
from src.common.llm.gemini import CostCalculator, GeminiCallResult, GeminiClient, gcp_labels, schema_to_prompt_string
from src.document_types.invoice.extraction.prompts import (
    BULK_FS_INVOICE_PROMPT,
    INVOICE_PROMPT,
    ITEM_EXTRACTION_PROMPT,
    excluded_pan_rules,
)
from src.document_types.invoice.extraction.schemas import (
    fs_invoice_response_schema,
    invoice_response_schema,
    item_response_schema,
)
from src.engine.extraction.engines.base import EngineCall, EngineOutput, EngineRequest

logger = logging.getLogger(__name__)

# Reference date for DD/MM vs MM/DD decisions: today in India, where these invoices are issued.
_REFERENCE_TZ = ZoneInfo("Asia/Kolkata")


class GeminiInvoiceEngine:
    name = "gemini"

    def __init__(
        self, client: GeminiClient, cost: CostCalculator, *, application: str, environment: Environment
    ) -> None:
        self._client = client
        self._cost = cost
        self._application = application
        self._environment = environment
        self._item_prompt = ITEM_EXTRACTION_PROMPT.replace(
            "SCHEMA_PLACEHOLDER", schema_to_prompt_string(item_response_schema)
        )

    # -- prompts --------------------------------------------------------------

    @staticmethod
    def _current_date() -> str:
        return datetime.now(_REFERENCE_TZ).strftime("%Y-%m-%d")

    def invoice_prompt(self, excluded_pans: list[str]) -> str:
        return INVOICE_PROMPT.format(
            current_date=self._current_date(), excluded_pan_rules=excluded_pan_rules(excluded_pans)
        )

    def fs_prompt(self) -> str:
        return BULK_FS_INVOICE_PROMPT.format(current_date=self._current_date())

    # -- calls ----------------------------------------------------------------

    async def _call(
        self, request: EngineRequest, *, context: str, prompt: str, schema: dict, max_tokens: int, repair: bool
    ) -> GeminiCallResult:
        labels = gcp_labels(
            application=self._application,
            environment=self._environment,
            caller_app="invoice",
            tenant_id=request.tenant_id,
        )
        return await asyncio.to_thread(
            self._client.generate_json,
            file_bytes=request.file_bytes,
            mime_type=request.mime_type,
            prompt=prompt,
            response_schema=schema,
            max_output_tokens=max_tokens,
            context=context,
            labels=labels,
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
                repair=False,  # base: invoice is direct parse only, no repair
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
            # Invoice-level call: hard fail, the exception propagates.
            invoice_result = await invoice_task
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

    @staticmethod
    async def _soft(task: asyncio.Task, block: str, errors: dict[str, str]) -> GeminiCallResult | None:
        try:
            return await task
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _, error_code, debug_detail = classify_exception(exc)
            reason = "a JSON parse error in the AI response" if isinstance(exc, json.JSONDecodeError) else "an error"
            logger.error(
                "[bulk_invoice] %s extraction failed, skipping | error_code=%s | exception_type=%s | detail=%s",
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

    def _combine(self, blocks: dict[str, tuple[str, GeminiCallResult | None]], errors: dict[str, str]) -> EngineOutput:
        """Base _combine_results: per-call data plus combined token usage."""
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
        cost = self._cost.calculate_cost(output.input_tokens, output.output_tokens)
        output.cost_usd = cost["total_cost_usd"]
        logger.info(
            "[bulk_gemini] Combined %d call(s) - input: %d, output: %d, cached: %d, soft_failures: %s | cost=$%.6f",
            len(calls),
            output.input_tokens,
            output.output_tokens,
            output.cached_tokens,
            list(errors) or "none",
            output.cost_usd,
        )
        return output
