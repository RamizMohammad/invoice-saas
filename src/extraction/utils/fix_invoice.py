"""
Invoice fixes after the model answers (same as the base code): everything after the model answered, whichever
model it was. Ported from the base project's BulkExtractionService.

  STAGE 4  null guard on the invoice block      ERROR if missing
           FS mapping (soft), signature block
  STAGE 5  QR corrections (gstin, invoice no, date, buyer gstin, total, IRN)
           else GSTIN checksum repair
           e-invoice flag, invoice normalisation (dates, charges, transport)
  STAGE 6  line items, as printed
  STAGE 7  final status, warnings, field confidence
"""

from __future__ import annotations

import logging
from typing import Any

from src.extraction.models.invoice import (
    AdditionalCharges,
    EwayBillDetails,
    InvoiceData,
    InvoiceExtraction,
    OtherCharge,
    Party,
    SignatureInfo,
    TransportDetails,
    eway_from_fs,
    flags_from_fs,
    gst_from_fs,
    line_items_from_block,
    number,
    party_from_fs,
    text,
)
from src.extraction.models.outcome import (
    EngineOutput,
    ExtractionOutcome,
    ExtractionStatus,
    FieldSource,
    Usage,
    Warning,
)
from src.extraction.utils.confidence import flatten
from src.extraction.utils.dates import normalize_date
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
) -> ExtractionOutcome:
    """Stages 4-7: turn the model's JSON into the invoice result."""
    blocks = engine_output.blocks
    extracted_data = blocks.get("invoice")
    if not extracted_data:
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
    extracted_data = dict(extracted_data)
    sources: dict[str, FieldSource] = {}

    # FS mapping (soft fail: sections stay None).
    fs_extracted = blocks.get("fs") or {}
    supplier = buyer = consignee = flags = gst = eway = None
    try:
        supplier = party_from_fs(fs_extracted.get("fs_supplier_info"), "supplier")
        buyer = party_from_fs(fs_extracted.get("fs_buyer_info"), "buyer")
        consignee = party_from_fs(fs_extracted.get("fs_consignee_info"), "consignee")
        flags = flags_from_fs(fs_extracted.get("fs_supplimentry_info"))
        gst = gst_from_fs(fs_extracted.get("fs_gst_info"))
        eway = eway_from_fs(fs_extracted.get("fs_eway_info"))
    except Exception:
        logger.error("FS data mapping failed", exc_info=True)

    # Signature block: model's reading of the signatory area + local checks.
    # Built even when FS failed so is_digitally_signed still surfaces.
    sig_block = fs_extracted.get("fs_signature_info") or {}
    legacy_block = fs_extracted.get("fs_supplimentry_info") or {}
    signatory_name = text(sig_block.get("signatureSupplierName"))
    signature = SignatureInfo(
        signatory_name=signatory_name,
        name_matches_supplier=name_matches_supplier(signatory_name, supplier.name if supplier else None),
        is_digitally_signed=is_digital_signed,
        is_signed=bool(sig_block.get("isSigned", legacy_block.get("isSigned", False))),
        is_stamped=bool(sig_block.get("isStamped", legacy_block.get("isStamped", False))),
        is_signed_inside_stamp=bool(sig_block.get("isStampedSigned", legacy_block.get("isStampedSigned", False))),
    )
    sources["signature.is_digitally_signed"] = FieldSource.DERIVED
    sources["signature.name_matches_supplier"] = FieldSource.DERIVED

    # ------------------------------------------------------------
    # STAGE 5 - QR corrections, else GSTIN checksum repair
    # ------------------------------------------------------------
    extracted_gstin = (text(extracted_data.get("extracted_gstin")) or "").upper()
    qr_data = None
    if qr_results:
        potential_qr = qr_results[0]["data"]
        if isinstance(potential_qr, dict) and potential_qr.get("type") == "GST E-Invoice":
            qr_data = potential_qr

    irn = None
    is_e_invoice = bool(extracted_data.get("is_e_invoice", False))
    if qr_data:
        qr_corrections = []
        qr_gstin = text(qr_data.get("SellerGstin"))
        qr_invoice_no = text(qr_data.get("InvoiceNo"))
        qr_invoice_date = text(qr_data.get("InvoiceDate"))
        qr_buyer_gstin = text(qr_data.get("BuyerGstin"))
        qr_total = qr_data.get("TotalValue")

        if qr_gstin:
            if qr_gstin != extracted_gstin:
                qr_corrections.append(f"gstin {extracted_gstin or '-'}->{qr_gstin}")
            extracted_gstin = qr_gstin
            sources["gstin"] = FieldSource.QR
        if qr_invoice_no:
            if qr_invoice_no != extracted_data.get("invoice_number"):
                qr_corrections.append("invoice_number")
            extracted_data["invoice_number"] = qr_invoice_no
            sources["invoice.invoice_number"] = FieldSource.QR
        if qr_invoice_date:
            if qr_invoice_date != extracted_data.get("invoice_date"):
                qr_corrections.append("invoice_date")
            extracted_data["invoice_date"] = qr_invoice_date
            sources["invoice.invoice_date"] = FieldSource.QR
        if qr_buyer_gstin:
            buyer = buyer or Party()
            if qr_buyer_gstin != buyer.gstin:
                qr_corrections.append("buyer_gstin")
            buyer.gstin = qr_buyer_gstin
            sources["buyer.gstin"] = FieldSource.QR
        if qr_total not in (None, ""):
            if number(qr_total) != number(extracted_data.get("invoice_total")):
                qr_corrections.append("invoice_total")
            extracted_data["invoice_total"] = qr_total
            sources["invoice.invoice_total"] = FieldSource.QR
        if qr_data.get("IRN"):
            irn = qr_data["IRN"]
            sources["irn"] = FieldSource.QR
        # A decoded, signed GST QR is proof of an e-invoice.
        is_e_invoice = True
        sources["is_e_invoice"] = FieldSource.QR
        if qr_corrections:
            logger.info("QR corrections applied | %s", " | ".join(qr_corrections))
    elif extracted_gstin and len(extracted_gstin) == 15:
        corrected_gstin, was_corrected = fix_gstin_checksum(extracted_gstin)
        if was_corrected:
            logger.info("GSTIN checksum corrected: %s -> %s", extracted_gstin, corrected_gstin)
            extracted_gstin = corrected_gstin
            sources["gstin"] = FieldSource.CHECKSUM

    invoice_data = _normalize_invoice_data(extracted_data)

    # ------------------------------------------------------------
    # STAGE 6 - line items as printed
    # ------------------------------------------------------------
    item_count, line_items = line_items_from_block(blocks.get("items"))
    if blocks.get("items") is not None:
        logger.info("Item extraction complete - OCR rows found: %d, items: %d", item_count, len(line_items))

    match_summary = None
    if products is not None:
        line_items, match_summary = match_products(line_items, products)

    result = InvoiceExtraction(
        gstin=extracted_gstin or None,
        is_e_invoice=is_e_invoice,
        irn=irn,
        po_number=text(extracted_data.get("po_number")),
        invoice=invoice_data,
        supplier=supplier,
        buyer=buyer,
        consignee=consignee,
        document_flags=flags,
        signature=signature,
        gst=gst,
        eway=eway,
        extracted_item_count=item_count,
        line_items=line_items,
    ).model_dump(mode="json")
    if match_summary is not None:
        result["product_match"] = match_summary

    # ------------------------------------------------------------
    # STAGE 7 - status, warnings, confidence
    # ------------------------------------------------------------
    warnings = [Warning(f"{block}_extraction_failed", message) for block, message in engine_output.errors.items()]
    status = ExtractionStatus.PARTIAL_SUCCESS if warnings else ExtractionStatus.SUCCESS
    message = (
        "Invoice data extracted successfully, but some sections could not be extracted"
        if warnings
        else "Data extracted successfully"
    )
    fields, item_fields = flatten(
        result, sources=sources, reported=engine_output.confidence, default=default_confidence
    )
    return ExtractionOutcome(
        status=status,
        message=message,
        usage=Usage(pages=0),
        engine=engine_output.engine,
        model_version=engine_output.model_version,
        result=result,
        fields=fields,
        line_items=item_fields,
        warnings=warnings,
    )


def _normalize_invoice_data(raw_data: dict[str, Any]) -> InvoiceData:
    """Base _normalize_bulk_invoice_data: safe defaults, dates to YYYY-MM-DD."""
    charges_raw = raw_data.get("additional_charges") or {}
    other_raw = charges_raw.get("other_charge") or {}
    transport_raw = raw_data.get("transport_details") or {}
    eway_raw = raw_data.get("ewaybill_details") or {}
    return InvoiceData(
        invoice_number=text(raw_data.get("invoice_number")),
        invoice_total=number(raw_data.get("invoice_total")),
        invoice_date=normalize_date(raw_data.get("invoice_date")) or None,
        additional_charges=AdditionalCharges(
            freight_charge=number(charges_raw.get("freight_charge"), 0) or 0,
            loading_charge=number(charges_raw.get("loading_charge"), 0) or 0,
            other_charge=OtherCharge(name=text(other_raw.get("name")), amount=number(other_raw.get("amount"), 0) or 0),
        ),
        transport_details=TransportDetails(
            transporter_name=text(transport_raw.get("transporter_name")),
            vehicle_number=text(transport_raw.get("vehicle_number")),
            awb_number=text(transport_raw.get("awb_number")),
        ),
        ewaybill_details=EwayBillDetails(
            ewaybill_number=text(eway_raw.get("ewaybill_number")),
            ewaybill_date=normalize_date(eway_raw.get("ewaybill_date")) or None,
        ),
    )
