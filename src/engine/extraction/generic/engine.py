"""
Gemini engine for schema-driven document types: one call, the type's prompt
and a response schema derived from its result model. JSON repair is on,
because statements and remittances can run to hundreds of rows.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from src.common.config.settings import Environment
from src.common.llm.gemini import CostCalculator, GeminiClient, gcp_labels
from src.engine.extraction.engines.base import EngineCall, EngineOutput, EngineRequest

logger = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 65535


class GeminiSchemaEngine:
    name = "gemini"

    def __init__(
        self,
        client: GeminiClient,
        cost: CostCalculator,
        *,
        doc_type: str,
        prompt: Callable[[EngineRequest], str],
        response_schema: dict,
        application: str,
        environment: Environment,
    ) -> None:
        self._client = client
        self._cost = cost
        self._doc_type = doc_type
        self._prompt = prompt
        self._schema = response_schema
        self._application = application
        self._environment = environment

    async def extract(self, request: EngineRequest) -> EngineOutput:
        labels = gcp_labels(
            application=self._application,
            environment=self._environment,
            caller_app=self._doc_type,
            tenant_id=request.tenant_id,
        )
        result = await asyncio.to_thread(
            self._client.generate_json,
            file_bytes=request.file_bytes,
            mime_type=request.mime_type,
            prompt=self._prompt(request),
            response_schema=self._schema,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            context=f"{self._doc_type}_extraction",
            labels=labels,
            repair=True,
        )
        output = EngineOutput(
            engine=self.name,
            model_version=self._client.model,
            blocks={self._doc_type: result.data},
            calls=[
                EngineCall(
                    f"{self._doc_type}_extraction", result.input_tokens, result.output_tokens, result.cached_tokens
                )
            ],
        )
        output.cost_usd = self._cost.calculate_cost(output.input_tokens, output.output_tokens)["total_cost_usd"]
        logger.info(
            "[%s] Gemini call | input=%d | output=%d | cost=$%.6f",
            self._doc_type,
            output.input_tokens,
            output.output_tokens,
            output.cost_usd,
        )
        return output
