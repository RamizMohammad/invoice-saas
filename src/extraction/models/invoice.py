"""
Invoice extraction output.

The shape follows the base InvoiceExtractionResponse with three kinds of change:
  * PO and matching fields are gone (provided_gstin, is_gstin_matched,
    is_open_po, item_matched_by_total, db_* item columns): extraction returns
    what the document says, validation is a separate product
  * public names are cleaned up; the Gemini-facing keys stay as the base had
    them, and the mapping is in from_engine_blocks() below
  * missing text is null rather than "", so "not found" and "found empty"
    cannot be confused

    base key                              output field
    ------------------------------------  -----------------------------------
    extracted_gstin                       gstin
    irn (from QR)                         irn
    invoice.*                             invoice.* (unchanged)
    fs_supplier_info.supplier_*           supplier.{name,gstin,pan,address}
    fs_buyer_info.buyer_*                 buyer.*
    fs_consignee_info.consignee_*         consignee.*
    fs_supplimentry_info.isOrignalInvocie document_flags.is_original_invoice
                        .isNotDuplicate   document_flags.is_not_duplicate
                        .isTaxInvocie     document_flags.is_tax_invoice
                        .isOverwriting    document_flags.overwriting_not_allowed
                        .isQRPresent      document_flags.qr_present
    signature_info.signatureSupplierName  signature.signatory_name
                  .isSubsetName           signature.name_matches_supplier
                  .isDigitalSigned        signature.is_digitally_signed
                  .isSigned / isStamped   signature.is_signed / is_stamped
                  .isStampedSigned        signature.is_signed_inside_stamp
    invoice.ewaybill_details.*            invoice.ewaybill_details.*
    fs_eway_info.*                        eway.* (None without an e-way bill page)
    fs_gst_info.scgst_mentioend           gst.cgst_sgst_mentioned
               .igst_mentioend            gst.igst_mentioned
               .gst_details.*.rate        gst.{cgst,sgst,igst}_rate
    item_information.extracted_item_count extracted_item_count
    item_information.items                line_items
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class OtherCharge(BaseModel):
    name: str | None = None
    amount: float = 0


class AdditionalCharges(BaseModel):
    freight_charge: float = 0
    loading_charge: float = 0
    other_charge: OtherCharge = Field(default_factory=OtherCharge)


class TransportDetails(BaseModel):
    transporter_name: str | None = None
    vehicle_number: str | None = None
    awb_number: str | None = None


class EwayBillDetails(BaseModel):
    ewaybill_number: str | None = None
    ewaybill_date: str | None = Field(default=None, description="YYYY-MM-DD")


class EwayBillInfo(BaseModel):
    """From the e-way bill page, when the document has one."""

    eway_bill_number: str | None = None
    eway_bill_date: str | None = Field(default=None, description="YYYY-MM-DD")
    document_number: str | None = None
    supplier_gstin: str | None = None
    recipient_gstin: str | None = None
    dispatch_pincode: str | None = None
    delivery_pincode: str | None = None
    total_invoice_amount: float | None = None


class InvoiceData(BaseModel):
    invoice_number: str | None = None
    invoice_date: str | None = Field(default=None, description="YYYY-MM-DD")
    invoice_total: float | None = None
    additional_charges: AdditionalCharges = Field(default_factory=AdditionalCharges)
    transport_details: TransportDetails = Field(default_factory=TransportDetails)
    ewaybill_details: EwayBillDetails = Field(default_factory=EwayBillDetails)


class Party(BaseModel):
    name: str | None = None
    gstin: str | None = None
    pan: str | None = None
    address: str | None = None


class DocumentFlags(BaseModel):
    is_original_invoice: bool = False
    is_not_duplicate: bool = False
    is_tax_invoice: bool = False
    overwriting_not_allowed: bool = False
    qr_present: bool = False


class SignatureInfo(BaseModel):
    signatory_name: str | None = None
    name_matches_supplier: bool = False
    is_digitally_signed: bool = False
    is_signed: bool = False
    is_stamped: bool = False
    is_signed_inside_stamp: bool = False


class GstInfo(BaseModel):
    cgst_sgst_mentioned: bool = False
    igst_mentioned: bool = False
    cgst_rate: float = 0.0
    sgst_rate: float = 0.0
    igst_rate: float = 0.0


class LineItem(BaseModel):
    serial_no: str | None = None
    description: str | None = None
    quantity: float | None = None
    unit: str | None = None
    unit_price: float | None = None
    amount: float | None = None
    discount_percentage: float | None = None
    hsn_code: str | None = None
    item_code: str | None = None
    vendor_article_code: str | None = None
    cgst_rate: float | None = None
    sgst_rate: float | None = None
    igst_rate: float | None = None


class MatchedLineItem(LineItem):
    """A line item matched to the customer's product list (only when one was sent with the upload)."""

    product_id: str | None = None
    db_product_name: str | None = None
    db_quantity: float | None = None
    db_unit_price: float | None = None
    db_unit: str | None = None
    db_hsn_code: str | None = None
    identified_through: str | None = Field(default=None, description="SpoItemID, MSN or Description")
    match_status: bool = Field(default=False, description="Matched, and the quantities agree")
    match_remark: str | None = None


class InvoiceExtraction(BaseModel):
    gstin: str | None = Field(
        default=None, description="Supplier GSTIN from the invoice header, QR-verified if present"
    )
    is_e_invoice: bool = False
    irn: str | None = None
    po_number: str | None = Field(default=None, description="PO reference as printed; not matched to any PO")
    invoice: InvoiceData = Field(default_factory=InvoiceData)
    supplier: Party | None = None
    buyer: Party | None = None
    consignee: Party | None = None
    document_flags: DocumentFlags | None = None
    signature: SignatureInfo = Field(default_factory=SignatureInfo)
    gst: GstInfo | None = None
    eway: EwayBillInfo | None = None
    extracted_item_count: int = 0
    line_items: list[LineItem | MatchedLineItem] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Engine blocks (Gemini schema keys) -> output models
# --------------------------------------------------------------------------


def text(value: Any) -> str | None:
    """Strip; empty or "Not Found" (the invoice prompt's sentinel) becomes None."""
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned if cleaned and cleaned.lower() != "not found" else None


def number(value: Any, default: float | None = None) -> float | None:
    if value is None or value == "":
        return default
    try:
        return float(str(value).replace(",", "")) if isinstance(value, str) else float(value)
    except (TypeError, ValueError):
        return default


def party_from_fs(block: dict | None, prefix: str) -> Party | None:
    if not block:
        return None
    return Party(
        name=text(block.get(f"{prefix}_name")),
        gstin=(text(block.get(f"{prefix}_gstin")) or "").upper() or None,
        pan=(text(block.get(f"{prefix}_pan")) or "").upper() or None,
        address=text(block.get(f"{prefix}_address")),
    )


def flags_from_fs(block: dict | None) -> DocumentFlags | None:
    if not block:
        return None
    return DocumentFlags(
        is_original_invoice=bool(block.get("isOrignalInvocie", False)),
        is_not_duplicate=bool(block.get("isNotDuplicate", False)),
        is_tax_invoice=bool(block.get("isTaxInvocie", False)),
        overwriting_not_allowed=bool(block.get("isOverwriting", False)),
        qr_present=bool(block.get("isQRPresent", False)),
    )


def gst_from_fs(block: dict | None) -> GstInfo | None:
    if not block:
        return None
    details = block.get("gst_details") or {}

    def rate(name: str) -> float:
        return number((details.get(name) or {}).get("rate"), 0.0) or 0.0

    return GstInfo(
        cgst_sgst_mentioned=bool(block.get("scgst_mentioend", False)),
        igst_mentioned=bool(block.get("igst_mentioend", False)),
        cgst_rate=rate("cgst"),
        sgst_rate=rate("sgst"),
        igst_rate=rate("igst"),
    )


def eway_from_fs(block: dict | None) -> EwayBillInfo | None:
    if not block:
        return None
    info = EwayBillInfo(
        eway_bill_number=text(block.get("eway_bill_number")),
        eway_bill_date=text(block.get("eway_bill_date")),
        document_number=text(block.get("document_number")),
        supplier_gstin=(text(block.get("supplier_gstin")) or "").upper() or None,
        recipient_gstin=(text(block.get("recipient_gstin")) or "").upper() or None,
        dispatch_pincode=text(block.get("dispatch_pincode")),
        delivery_pincode=text(block.get("delivery_pincode")),
        total_invoice_amount=number(block.get("total_invoice_amount")) or None,
    )
    # A document without an e-way bill page comes back all empty: report no section at all.
    return info if any(v is not None for v in info.model_dump().values()) else None


def line_items_from_block(block: dict | None) -> tuple[int, list[LineItem]]:
    if not block:
        return 0, []
    items: list[LineItem] = []
    for row in block.get("item_info") or []:
        if not isinstance(row, dict):
            continue
        items.append(
            LineItem(
                serial_no=text(row.get("serial_no")),
                description=text(row.get("description")),
                quantity=number(row.get("quantity")),
                unit=(text(row.get("unit")) or "").upper() or None,
                unit_price=number(row.get("unit_price")),
                amount=number(row.get("amount")),
                discount_percentage=number(row.get("discount_percentage")),
                hsn_code=text(row.get("hsn_code")),
                item_code=text(row.get("item_code")),
                vendor_article_code=text(row.get("vendor_article_code")),
                cgst_rate=number(row.get("cgst_rate")),
                sgst_rate=number(row.get("sgst_rate")),
                igst_rate=number(row.get("igst_rate")),
            )
        )
    count = block.get("ocr_item_count")
    return (int(count) if isinstance(count, int | float) else len(items)), items
