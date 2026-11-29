"""Invoices (India, GST): doc_type "invoice"."""

from __future__ import annotations

from src.common.config.settings import Settings
from src.document_types.invoice.extraction.models import InvoiceExtraction, LineItem
from src.extraction.registry import DocumentTypeSpec, ResultSchema, register_document_type


def build_invoice_extractor(settings: Settings):
    # Imported on first use: the pipeline pulls in OpenCV and the QR decoder, which only the worker needs.
    from src.document_types.invoice.extraction.factory import build_invoice_extractor as build

    return build(settings)


register_document_type(
    DocumentTypeSpec(
        name="invoice",
        label="Invoice",
        description="Tax invoices and e-invoices: header, parties, GST, signature, QR/IRN and line items.",
        extractor=build_invoice_extractor,
        result_schema=ResultSchema(InvoiceExtraction, LineItem),
    )
)
