"""
Engine reading -> MasterInvoice.

Both engines read invoices with the same prompts and answer in the prompts' JSON
(the `invoice`, `fs` and `items` blocks of src/extraction/schemas/invoice.py; the rules
engine fills the same blocks). This is the one place that JSON is read: everything after
it works on the master format only.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from src.extraction.master.model import STATES, MasterGst, MasterInvoice, MasterParty
from src.extraction.models.invoice import (
    AdditionalCharges,
    EwayBillDetails,
    InvoiceData,
    OtherCharge,
    TransportDetails,
    eway_from_fs,
    flags_from_fs,
    gst_from_fs,
    line_items_from_block,
    number,
    party_from_fs,
    text,
)
from src.extraction.utils.dates import normalize_date
from src.extraction.utils.gstin import is_valid_gstin


class Unparsed(dict):
    """Printed values the builder could not normalise: {path: text as printed}."""


def iso_date(value: Any) -> str | None:
    """YYYY-MM-DD for a real calendar date, else None."""
    normalised = normalize_date(value) if value not in (None, "") else ""
    try:
        return date.fromisoformat(normalised).isoformat() if normalised else None
    except ValueError:
        return None


def clean_hsn(value: str | None) -> str | None:
    if value is None:
        return None
    digits = "".join(ch for ch in value if ch.isdigit())
    return digits or None


def state_of(gstin: str | None) -> tuple[str | None, str | None]:
    if not is_valid_gstin(gstin):
        return None, None
    code = gstin[:2]  # type: ignore[index]
    return code, STATES.get(code)


def _party(block: dict | None, prefix: str) -> MasterParty | None:
    party = party_from_fs(block, prefix)
    if party is None:
        return None
    data = party.model_dump()
    for key in ("gstin", "pan"):
        if data[key]:
            data[key] = data[key].replace(" ", "") or None
    return MasterParty(**data)


def _date(raw: dict, key: str, path: str, unparsed: Unparsed) -> str | None:
    value = text(raw.get(key))
    parsed = iso_date(value)
    if value and parsed is None:
        unparsed[path] = value
    return parsed


def from_engine(blocks: dict[str, Any]) -> tuple[MasterInvoice, Unparsed]:
    """The engine's blocks as a MasterInvoice, plus the printed values that could not be normalised."""
    unparsed = Unparsed()
    raw = dict(blocks.get("invoice") or {})
    fs = blocks.get("fs") or {}

    charges = raw.get("additional_charges") or {}
    other = charges.get("other_charge") or {}
    transport = raw.get("transport_details") or {}
    eway_raw = raw.get("ewaybill_details") or {}
    invoice = InvoiceData(
        invoice_number=text(raw.get("invoice_number")),
        invoice_date=_date(raw, "invoice_date", "invoice.invoice_date", unparsed),
        invoice_total=number(raw.get("invoice_total")),
        additional_charges=AdditionalCharges(
            freight_charge=number(charges.get("freight_charge"), 0) or 0,
            loading_charge=number(charges.get("loading_charge"), 0) or 0,
            other_charge=OtherCharge(name=text(other.get("name")), amount=number(other.get("amount"), 0) or 0),
        ),
        transport_details=TransportDetails(
            transporter_name=text(transport.get("transporter_name")),
            vehicle_number=(text(transport.get("vehicle_number")) or "").replace(" ", "").upper() or None,
            awb_number=text(transport.get("awb_number")),
        ),
        ewaybill_details=EwayBillDetails(
            ewaybill_number=(text(eway_raw.get("ewaybill_number")) or "").replace(" ", "") or None,
            ewaybill_date=_date(eway_raw, "ewaybill_date", "invoice.ewaybill_details.ewaybill_date", unparsed),
        ),
    )

    gst_info = gst_from_fs(fs.get("fs_gst_info"))
    eway = eway_from_fs(fs.get("fs_eway_info"))
    if eway is not None:
        eway_fs = fs.get("fs_eway_info") or {}
        eway.eway_bill_date = _date(eway_fs, "eway_bill_date", "eway.eway_bill_date", unparsed)
        eway.eway_bill_number = (eway.eway_bill_number or "").replace(" ", "") or None

    count, items = line_items_from_block(blocks.get("items"))
    for item in items:
        item.hsn_code = clean_hsn(item.hsn_code)

    gstin = (text(raw.get("extracted_gstin")) or "").replace(" ", "").upper() or None
    master = MasterInvoice(
        gstin=gstin,
        is_e_invoice=bool(raw.get("is_e_invoice", False)),
        po_number=text(raw.get("po_number")),
        invoice=invoice,
        supplier=_party(fs.get("fs_supplier_info"), "supplier"),
        buyer=_party(fs.get("fs_buyer_info"), "buyer"),
        consignee=_party(fs.get("fs_consignee_info"), "consignee"),
        document_flags=flags_from_fs(fs.get("fs_supplimentry_info")),
        gst=MasterGst(**gst_info.model_dump()) if gst_info else None,
        eway=eway,
        extracted_item_count=count,
        line_items=items,
    )
    return master, unparsed


def derive(master: MasterInvoice) -> None:
    """Values that follow from others: state codes, the tax type, the sum of line amounts."""
    if master.supplier is not None and not master.supplier.gstin and master.gstin:
        master.supplier.gstin = master.gstin
    for party in (master.supplier, master.buyer, master.consignee):
        if party is not None:
            party.state_code, party.state = state_of(party.gstin)

    if master.gst is not None:
        gst = master.gst
        if gst.igst_rate > 0 and not (gst.cgst_rate or gst.sgst_rate):
            gst.tax_type = "inter_state"
        elif (gst.cgst_rate or gst.sgst_rate) and not gst.igst_rate:
            gst.tax_type = "intra_state"
        elif gst.igst_mentioned != gst.cgst_sgst_mentioned:
            gst.tax_type = "inter_state" if gst.igst_mentioned else "intra_state"
        else:
            supplier_state = master.supplier.state_code if master.supplier else state_of(master.gstin)[0]
            buyer_state = master.buyer.state_code if master.buyer else None
            if supplier_state and buyer_state:
                gst.tax_type = "intra_state" if supplier_state == buyer_state else "inter_state"

    amounts = [item.amount for item in master.line_items]
    if amounts and all(a is not None for a in amounts):
        master.totals.items_amount = round(sum(amounts), 2)  # type: ignore[arg-type]
