"""
Engine slots in EXTRACTION__ENGINE_ORDER, shared by every document type.

Each type passes `gemini`, a function that builds its Gemini engine (the
invoice's three-call engine or a schema engine). The same function builds the
text engine behind light-ocr, so the OCR path uses the type's own prompts.
Unconfigured engines are skipped.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from src.common.config.settings import Settings
from src.common.llm.gemini import CostCalculator, GeminiClient
from src.extraction.engines.base import ExtractionEngine
from src.extraction.engines.canned import CannedEngine
from src.extraction.engines.inhouse import InHouseEngine
from src.extraction.engines.lightocr import LightOcrEngine
from src.extraction.engines.router import EngineSlot

logger = logging.getLogger(__name__)

GeminiFactory = Callable[[GeminiClient, CostCalculator], ExtractionEngine]


def configured_engine_names(settings: Settings) -> list[str]:
    """The engines build_engine_slots would build, read from settings alone (nothing is imported or built)."""
    names: list[str] = []
    for name in settings.extraction.engine_order:
        if (
            (name == "lightocr" and settings.lightocr.enabled and settings.gemini.enabled)
            or (name == "inhouse" and settings.inhouse.enabled)
            or (name == "gemini" and settings.gemini.enabled)
            or (name == "loadtest" and not settings.app.is_production)
        ):
            names.append(name)
    return names


def build_engine_slots(settings: Settings, gemini: GeminiFactory) -> list[EngineSlot]:
    slots: list[EngineSlot] = []
    gemini_client: GeminiClient | None = None

    def gemini_engine() -> ExtractionEngine:
        nonlocal gemini_client
        if gemini_client is None:  # one Vertex client shared by the OCR text path and the vision fallback
            gemini_client = GeminiClient(settings.gemini)
        return gemini(gemini_client, CostCalculator(settings.gemini))

    for name in settings.extraction.engine_order:
        if name == "lightocr" and settings.lightocr.enabled:
            if not settings.gemini.enabled:
                logger.warning("light-ocr is set but Gemini is not; light-ocr needs Gemini to read its text")
                continue
            slots.append(
                EngineSlot(
                    LightOcrEngine(settings.lightocr, gemini_engine()),
                    timeout_seconds=settings.lightocr.timeout_seconds + settings.gemini.timeout_seconds,
                    min_confidence=settings.lightocr.min_confidence,
                )
            )
        elif name == "inhouse" and settings.inhouse.enabled:
            slots.append(
                EngineSlot(
                    InHouseEngine(settings.inhouse),
                    timeout_seconds=settings.inhouse.timeout_seconds,
                    min_confidence=settings.inhouse.min_confidence,
                )
            )
        elif name == "gemini" and settings.gemini.enabled:
            slots.append(EngineSlot(gemini_engine(), timeout_seconds=settings.gemini.timeout_seconds))
        elif name == "loadtest" and not settings.app.is_production:
            slots.append(EngineSlot(CannedEngine(settings.extraction.loadtest_delay_seconds), timeout_seconds=60))
    return slots
