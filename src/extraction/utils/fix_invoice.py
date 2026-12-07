"""
Invoice fixes after the model answers (same as the base code): everything after the model answered, whichever
model it was. Ported from the base project's BulkExtractionService.

  STAGE 4  null guard on the invoice block      ERROR if missing
           the engine's reading -> MasterInvoice (src/extraction/master/build.py), signature block
  STAGE 5  QR corrections (gstin, invoice no, date, buyer gstin, total, IRN)
           else GSTIN checksum repair
           e-invoice flag, invoice normalisation (dates, charges, transport)
  STAGE 6  line items, as printed
  STAGE 7  derived values and cross-checks (master/checks.py), then the API result, warnings
           and field confidence (mappings/bear_docs_api.py)
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from src.extraction.mappings.bear_docs_api import to_outcome
from src.extraction.master.build import derive, from_engine, iso_date
from src.extraction.master.checks import run_checks
from src.extraction.master.model import MasterInvoice, MasterParty
from src.extraction.models.invoice import SignatureInfo, number, text
from src.extraction.models.outcome import EngineOutput, ExtractionOutcome, ExtractionStatus, FieldSource, Usage
from src.extraction.utils.gstin import fix_gstin_checksum
from src.extraction.utils.products import match_products
from src.extraction.utils.signature import name_matches_supplier

logger = logging.getLogger(__name__)


def post_process(
    engine_output: EngineOutput,
    qr_results: list[dict[str, Any]],
    is_digital_signed: bool,
    *,
    default_confidence: float,
    products: list[dict[str, Any]] | None = None,
    today: date | None = None,
) -> ExtractionOutcome:
    """
    The engine's reading -> MasterInvoice -> fixes and checks on the master -> the API result.
    Nothing after from_engine() reads the engine's JSON.
    """
    if not engine_output.blocks.get("invoice"):
        logger.error("Invoice extraction returned no data | engine=%s", engine_output.engine)
        return ExtractionOutcome(
            status=ExtractionStatus.ERROR,
            message="Extraction failed",
            usage=Usage(pages=0),
            engine=engine_output.engine,
            model_version=engine_output.model_version,
            error_code="engine_empty_result",
            error_message="The extraction engine returned no invoice data.",
        )

    # STAGE 4 - the engine's reading as the master format.
    master, unparsed = from_engine(engine_output.blocks)
    sources: dict[str, FieldSource] = {}

    # Signature: the engine's reading of the signatory area + local checks.
    sig_block = (engine_output.blocks.get("fs") or {}).get("fs_signature_info") or {}
    legacy_block = (engine_output.blocks.get("fs") or {}).get("fs_supplimentry_info") or {}
    signatory_name = text(sig_block.get("signatureSupplierName"))
    master.signature = SignatureInfo(
        signatory_name=signatory_name,
        name_matches_supplier=name_matches_supplier(signatory_name, master.supplier.name if master.supplier else None),
        is_digitally_signed=is_digital_signed,
        is_signed=bool(sig_block.get("isSigned", legacy_block.get("isSigned", False))),
        is_stamped=bool(sig_block.get("isStamped", legacy_block.get("isStamped", False))),
        is_signed_inside_stamp=bool(sig_block.get("isStampedSigned", legacy_block.get("isStampedSigned", False))),
    )
    sources["signature.is_digitally_signed"] = FieldSource.DERIVED
    sources["signature.name_matches_supplier"] = FieldSource.DERIVED

    # STAGE 5 - QR corrections, else GSTIN checksum repair.
    qr_data = None
    if qr_results:
        potential_qr = qr_results[0]["data"]
        if isinstance(potential_qr, dict) and potential_qr.get("type") == "GST E-Invoice":
            qr_data = potential_qr
    if qr_data:
        _apply_qr(master, qr_data, sources)
    elif master.gstin and len(master.gstin) == 15:
        corrected_gstin, was_corrected = fix_gstin_checksum(master.gstin)
        if was_corrected:
            logger.info("GSTIN checksum corrected: %s -> %s", master.gstin, corrected_gstin)
            # Every copy of the same number (supplier block, e-way bill page) is repaired the same way.
            if master.supplier is not None and master.supplier.gstin == master.gstin:
                master.supplier.gstin = corrected_gstin
                sources["supplier.gstin"] = FieldSource.CHECKSUM
            if master.eway is not None and master.eway.supplier_gstin == master.gstin:
                master.eway.supplier_gstin = corrected_gstin
                sources["eway.supplier_gstin"] = FieldSource.CHECKSUM
            master.gstin = corrected_gstin
            sources["gstin"] = FieldSource.CHECKSUM

    # STAGE 6 - line items as printed, then the optional product list.
    if engine_output.blocks.get("items") is not None:
        logger.info(
            "Item extraction complete - OCR rows found: %d, items: %d",
            master.extracted_item_count,
            len(master.line_items),
        )
    if products is not None:
        master.line_items, master.product_match = match_products(master.line_items, products)

    # STAGE 7 - derived values, cross-checks, then the API result.
    derive(master)
    master.checks = run_checks(master, unparsed=unparsed, today=today)
    failed = master.failed_checks()
    if failed:
        logger.info("Checks failed | %s", ", ".join(sorted({c.code for c in failed})))
    return to_outcome(master, engine_output, sources=sources, default_confidence=default_confidence)


def _apply_qr(master: MasterInvoice, qr_data: dict[str, Any], sources: dict[str, FieldSource]) -> None:
    """A decoded, signed e-invoice QR overrides what was read: it is signed by the IRP."""
    corrections = []
    qr_gstin = text(qr_data.get("SellerGstin"))
    qr_invoice_no = text(qr_data.get("InvoiceNo"))
    qr_invoice_date = iso_date(text(qr_data.get("InvoiceDate")))
    qr_buyer_gstin = text(qr_data.get("BuyerGstin"))
    qr_total = number(qr_data.get("TotalValue"))
    if qr_gstin:
        if qr_gstin != master.gstin:
            corrections.append(f"gstin {master.gstin or '-'}->{qr_gstin}")
        master.gstin = qr_gstin
        sources["gstin"] = FieldSource.QR
    if qr_invoice_no:
        if qr_invoice_no != master.invoice.invoice_number:
            corrections.append("invoice_number")
        master.invoice.invoice_number = qr_invoice_no
        sources["invoice.invoice_number"] = FieldSource.QR
    if qr_invoice_date:
        if qr_invoice_date != master.invoice.invoice_date:
            corrections.append("invoice_date")
        master.invoice.invoice_date = qr_invoice_date
        sources["invoice.invoice_date"] = FieldSource.QR
    if qr_buyer_gstin:
        master.buyer = master.buyer or MasterParty()
        if qr_buyer_gstin != master.buyer.gstin:
            corrections.append("buyer_gstin")
        master.buyer.gstin = qr_buyer_gstin
        sources["buyer.gstin"] = FieldSource.QR
    if qr_total is not None:
        if qr_total != master.invoice.invoice_total:
            corrections.append("invoice_total")
        master.invoice.invoice_total = qr_total
        sources["invoice.invoice_total"] = FieldSource.QR
    if qr_data.get("IRN"):
        master.irn = qr_data["IRN"]
        sources["irn"] = FieldSource.QR
    master.is_e_invoice = True
    sources["is_e_invoice"] = FieldSource.QR
    if corrections:
        logger.info("QR corrections applied | %s", " | ".join(corrections))
