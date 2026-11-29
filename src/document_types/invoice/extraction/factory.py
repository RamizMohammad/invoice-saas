"""Builds the invoice extractor from settings (registered in src/document_types/invoice/doc_type.py)."""

from __future__ import annotations

from src.common.config.settings import Settings
from src.document_types.invoice.extraction.gemini_engine import GeminiInvoiceEngine
from src.document_types.invoice.extraction.pipeline import InvoiceExtractor
from src.document_types.invoice.qr.file_processor import FileProcessor
from src.extraction.engines.router import EngineRouter, EngineSlot
from src.extraction.engines.slots import build_engine_slots as shared_engine_slots


def build_engine_slots(settings: Settings) -> list[EngineSlot]:
    return shared_engine_slots(
        settings,
        lambda client, cost: GeminiInvoiceEngine(
            client, cost, application=settings.app.name, environment=settings.app.environment
        ),
    )


def build_invoice_extractor(settings: Settings) -> InvoiceExtractor:
    return InvoiceExtractor(
        EngineRouter(build_engine_slots(settings)),
        FileProcessor(pdf_dpi=settings.extraction.qr_pdf_dpi, max_pages=settings.extraction.qr_max_pages),
        default_confidence=settings.extraction.default_confidence,
    )
