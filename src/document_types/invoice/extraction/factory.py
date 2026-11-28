"""Builds the invoice extractor from settings (registered in src/document_types/invoice/doc_type.py)."""

from __future__ import annotations

from src.common.config.settings import Settings
from src.common.llm.gemini import CostCalculator, GeminiClient
from src.document_types.invoice.extraction.gemini_engine import GeminiInvoiceEngine
from src.document_types.invoice.extraction.pipeline import InvoiceExtractor
from src.document_types.invoice.qr.file_processor import FileProcessor
from src.engine.extraction.engines.canned import CannedEngine
from src.engine.extraction.engines.inhouse import InHouseEngine
from src.engine.extraction.engines.router import EngineRouter, EngineSlot


def build_engine_slots(settings: Settings) -> list[EngineSlot]:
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
            engine = GeminiInvoiceEngine(
                GeminiClient(settings.gemini),
                CostCalculator(settings.gemini),
                application=settings.app.name,
                environment=settings.app.environment,
            )
            slots.append(EngineSlot(engine, timeout_seconds=settings.gemini.timeout_seconds))
        elif name == "loadtest" and not settings.app.is_production:
            slots.append(EngineSlot(CannedEngine(settings.extraction.loadtest_delay_seconds), timeout_seconds=60))
    return slots


def build_invoice_extractor(settings: Settings) -> InvoiceExtractor:
    return InvoiceExtractor(
        EngineRouter(build_engine_slots(settings)),
        FileProcessor(pdf_dpi=settings.extraction.qr_pdf_dpi, max_pages=settings.extraction.qr_max_pages),
        default_confidence=settings.extraction.default_confidence,
    )
