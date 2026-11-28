"""Invoices (India, GST): the first document type. Routes at /api/invoices."""

from __future__ import annotations

from src.document_types.invoice.extraction.factory import build_invoice_extractor
from src.document_types.invoice.extraction.models import InvoiceExtraction, LineItem
from src.engine.extraction.registry import DocumentTypeSpec, ResultSchema, register_document_type

register_document_type(
    DocumentTypeSpec(
        name="invoice",
        slug="invoices",
        label="Invoice",
        description="Tax invoices and e-invoices: header, parties, GST, signature, QR/IRN and line items.",
        extractor=build_invoice_extractor,
        result_schema=ResultSchema(InvoiceExtraction, LineItem),
    )
)
