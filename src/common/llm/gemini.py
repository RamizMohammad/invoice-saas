"""
Gemini on Vertex AI, ported from the base project's GeminiService.

What is kept as it was:
  * Vertex client built from a service-account key
  * call settings: temperature 0, top_p 0.1, top_k 1, JSON mime type and a
    response_schema per call
  * empty-response handling (TypeError "NoneType" -> ValueError)
  * text taken from candidates[0].content.parts[0].text
  * parsing: safe_json_loads; for calls that allow it, a Gemini repair call
    when parsing fails (_string_to_json)
  * token counts read from usage_metadata
  * GCP cost labels on every call

What changed:
  * settings come from GeminiSettings, not module-level env reads
  * labels carry the platform name and the tenant, so GCP billing can be
    split per tenant; nothing names a client company
  * calls are synchronous like the base and are run with asyncio.to_thread
    by the engine, which keeps the three calls truly parallel
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from src.common.config.settings import Environment, GeminiSettings
from src.common.llm.json_cleaner import safe_json_loads

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Schema dict -> readable contract injected into a prompt (base: schema_to_prompt_string)
# --------------------------------------------------------------------------


def schema_to_prompt_string(schema: dict) -> str:
    lines: list[str] = []

    def parse_properties(properties: dict, required_fields: list, indent: int = 0) -> None:
        pad = "  " * indent
        for name, meta in properties.items():
            field_type = str(meta.get("type", "unknown")).lower()
            description = meta.get("description", "")
            note = "required" if name in required_fields else "null if not found"
            desc_part = f"  // {description}" if description else ""

            if field_type == "object":
                lines.append(f'{pad}"{name}": {{  // object, {note}{desc_part}')
                parse_properties(meta.get("properties", {}), meta.get("required", []), indent + 1)
                lines.append(f"{pad}}}")
            elif field_type == "array":
                items = meta.get("items", {})
                lines.append(f'{pad}"{name}": [  // array, {note}{desc_part}')
                if str(items.get("type", "")).lower() == "object":
                    lines.append(f"{pad}  {{")
                    parse_properties(items.get("properties", {}), items.get("required", []), indent + 2)
                    lines.append(f"{pad}  }}")
                lines.append(f"{pad}]")
            else:
                lines.append(f'{pad}"{name}": <{field_type}, {note}>{desc_part}')

    lines.append("{")
    parse_properties(schema.get("properties", {}), schema.get("required", []), indent=1)
    lines.append("}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Raw text -> dict, with an optional repair round trip (base: _string_to_json)
# --------------------------------------------------------------------------


def string_to_json(raw: str, context: str, repair_fn: Callable[[str, str], str]) -> dict:
    try:
        result = safe_json_loads(raw, context=context)
        logger.debug("[%s] Parsed successfully on first attempt.", context)
        return result
    except json.JSONDecodeError as exc:
        logger.warning("[%s] safe_json_loads failed (%s). Escalating to Gemini repair...", context, exc)

    repaired_raw = repair_fn(raw, context)
    result = safe_json_loads(repaired_raw, context=context + "_repaired")
    logger.info("[%s] Parsed successfully after repair.", context)
    return result


# --------------------------------------------------------------------------
# Labels (base: common/gemini/labels.py, without call-stack inspection)
# --------------------------------------------------------------------------


def _sanitize_label(value: str) -> str:
    cleaned = value.lower().replace(".", "_").replace(" ", "_")
    return re.sub(r"[^a-z0-9_-]", "", cleaned)[:63]


def gcp_labels(*, application: str, environment: Environment, caller_app: str, tenant_id: str | None) -> dict:
    labels = {
        "application": _sanitize_label(application),
        "environment": _sanitize_label(environment.value),
        "caller_app": _sanitize_label(caller_app),
    }
    if tenant_id:
        labels["tenant"] = _sanitize_label(tenant_id)
    return labels


# --------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------


@dataclass
class GeminiCallResult:
    data: dict[str, Any]
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    raw_response: str = field(repr=False)


class GeminiClient:
    """One Vertex client per process; safe to share across threads."""

    def __init__(self, settings: GeminiSettings, *, client: Any | None = None) -> None:
        self._settings = settings
        self.model = settings.model
        self._client = client if client is not None else self._build_client(settings)

    @staticmethod
    def _build_client(settings: GeminiSettings) -> Any:
        from google import genai
        from google.oauth2 import service_account

        if settings.credentials_json is not None:
            info = json.loads(settings.credentials_json.get_secret_value())
        elif settings.credentials_file:
            with open(settings.credentials_file, encoding="utf-8") as handle:
                info = json.load(handle)
        else:
            raise ValueError("Gemini is not configured: set GEMINI__CREDENTIALS_JSON or GEMINI__CREDENTIALS_FILE")

        # Keys pasted into env vars often carry escaped newlines (base: GeminiCredentials.to_dict).
        if isinstance(info.get("private_key"), str):
            info["private_key"] = info["private_key"].replace("\\n", "\n")

        credentials = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        project = settings.project_id or info.get("project_id")
        client = genai.Client(vertexai=True, project=project, location=settings.location, credentials=credentials)
        logger.info("Vertex AI Gemini client initialized | project=%s | model=%s", project, settings.model)
        return client

    # -- generation ---------------------------------------------------------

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
    ) -> GeminiCallResult:
        """
        One document call. `repair=True` sends unparseable output back to
        Gemini once (the base did this for item extraction only).
        """
        from google.genai import types

        logger.debug("[%s] Sending request to Gemini (mime_type: %s)", context, mime_type)
        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=[types.Part.from_bytes(data=file_bytes, mime_type=mime_type), prompt],
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    top_p=0.1,
                    top_k=1,
                    max_output_tokens=max_output_tokens,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                    labels=labels,
                ),
            )
        except TypeError as exc:
            if "NoneType" in str(exc):
                raise ValueError(f"Gemini returned empty response for {context}") from exc
            raise

        input_tokens, output_tokens, cached_tokens = self.extract_token_counts(response)
        logger.debug(
            "[%s] Tokens - input: %d, output: %d, cached: %d", context, input_tokens, output_tokens, cached_tokens
        )

        try:
            raw = response.candidates[0].content.parts[0].text
        except (AttributeError, IndexError, TypeError):
            raise ValueError(f"Gemini returned no textual content for {context}") from None

        if repair:
            data = string_to_json(raw, context, lambda broken, ctx: self._repair_json(broken, ctx, labels))
        else:
            data = safe_json_loads(raw, context=context)

        if not isinstance(data, dict):
            raise ValueError(f"{context} did not return a JSON object")

        return GeminiCallResult(data, input_tokens, output_tokens, cached_tokens, raw)

    def _repair_json(self, broken: str, context: str, labels: dict) -> str:
        from google.genai import types

        repair_prompt = f"""
The following JSON is malformed.
Fix formatting issues only.
Do NOT modify values.
Return ONLY valid JSON with no explanation and no markdown.

{broken}
"""
        response = self._client.models.generate_content(
            model=self.model,
            contents=repair_prompt,
            config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json", labels=labels),
        )
        try:
            return response.candidates[0].content.parts[0].text
        except (AttributeError, IndexError, TypeError):
            raise ValueError(f"[{context}] JSON repair attempt failed - Gemini returned no content") from None

    @staticmethod
    def extract_token_counts(response: Any) -> tuple[int, int, int]:
        usage = getattr(response, "usage_metadata", None)
        input_tokens = getattr(usage, "prompt_token_count", 0) or 0
        output_tokens = getattr(usage, "candidates_token_count", 0) or 0
        cached_tokens = getattr(usage, "cached_content_token_count", 0) or 0
        return input_tokens, output_tokens, cached_tokens


class CostCalculator:
    """Gemini usage cost in USD (base: utils/cost_calculator.py), prices from settings."""

    def __init__(self, settings: GeminiSettings) -> None:
        self._input = settings.input_token_cost_per_m
        self._output = settings.output_token_cost_per_m

    def calculate_cost(self, input_tokens: int, output_tokens: int) -> dict:
        input_cost = (input_tokens / 1_000_000) * self._input
        output_cost = (output_tokens / 1_000_000) * self._output
        return {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "input_cost_usd": round(input_cost, 6),
            "output_cost_usd": round(output_cost, 6),
            "total_cost_usd": round(input_cost + output_cost, 6),
        }
