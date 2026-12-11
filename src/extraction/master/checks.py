"""
Cross-checks on a MasterInvoice: the fields of an invoice must agree with each other and
with GST rules. Every check that applies is recorded on master.checks, passed or not.
A failed check names the fields it doubts; their confidence is capped at DOUBT_CONFIDENCE,
so they go to review, and the check's message becomes a warning.

    gstin_valid              each GSTIN has a valid format and check character
    pan_matches_gstin        a party's PAN is characters 3-12 of its GSTIN
    tax_type_matches_states  CGST+SGST when supplier and buyer are in one state, IGST across states
    cgst_equals_sgst         the CGST and SGST rates are equal
    line_arithmetic          quantity x unit price (less discount) gives the line amount
    items_within_total       the line amounts do not exceed the invoice total
    total_adds_up            line amounts + charges + GST give the invoice total
    hsn_format               HSN/SAC codes have 4, 6 or 8 digits
    date_readable            printed dates could be read as calendar dates
    invoice_date_plausible   the invoice date is not before GST (2017-07-01) or in the future
    eway_matches_invoice     the e-way bill page names this invoice, supplier and amount

Tolerances are for rounding: 1 rupee or 1% on a line, 2% (and 5 rupees) on the invoice.
"""

from __future__ import annotations

from datetime import date

from src.extraction.master.build import Unparsed
from src.extraction.master.model import Check, MasterGst, MasterInvoice, TaxType
from src.extraction.utils.gstin import is_valid_gstin, pan_of

DOUBT_CONFIDENCE = 0.5
GST_START = date(2017, 7, 1)


def _close(a: float, b: float, *, pct: float, floor: float) -> bool:
    return abs(a - b) <= max(floor, pct * max(abs(a), abs(b)))


def printed_tax_type(gst: MasterGst | None) -> TaxType | None:
    """The tax type the invoice itself shows (rates, else the labels), not the derived one."""
    if gst is None:
        return None
    if gst.igst_rate > 0 and not (gst.cgst_rate or gst.sgst_rate):
        return "inter_state"
    if (gst.cgst_rate or gst.sgst_rate) and not gst.igst_rate:
        return "intra_state"
    if gst.igst_mentioned != gst.cgst_sgst_mentioned:
        return "inter_state" if gst.igst_mentioned else "intra_state"
    return None


def run_checks(master: MasterInvoice, *, unparsed: Unparsed | None = None, today: date | None = None) -> list[Check]:
    today = today or date.today()
    checks: list[Check] = []

    def check(code: str, passed: bool, message: str, fields: list[str] | None = None) -> None:
        checks.append(Check(code=code, passed=passed, message=message, fields=fields if not passed else []))

    # -- identities -----------------------------------------------------------
    gstins = {"gstin": master.gstin}
    for name in ("supplier", "buyer", "consignee"):
        party = getattr(master, name)
        if party is not None:
            gstins[f"{name}.gstin"] = party.gstin
    if master.eway is not None:
        gstins["eway.supplier_gstin"] = master.eway.supplier_gstin
        gstins["eway.recipient_gstin"] = master.eway.recipient_gstin
    for path, gstin in gstins.items():
        if gstin:
            valid = is_valid_gstin(gstin)
            check("gstin_valid", valid, f"{path} {gstin} is not a valid GSTIN (format or check character).", [path])

    for name in ("supplier", "buyer", "consignee"):
        party = getattr(master, name)
        if party is not None and party.pan and is_valid_gstin(party.gstin):
            check(
                "pan_matches_gstin",
                party.pan == pan_of(party.gstin),
                f"{name} PAN {party.pan} is not the PAN in its GSTIN {party.gstin}.",
                [f"{name}.pan", f"{name}.gstin"],
            )

    # -- tax --------------------------------------------------------------------
    gst = master.gst
    printed = printed_tax_type(gst)
    supplier_state = master.supplier.state_code if master.supplier else None
    if supplier_state is None and is_valid_gstin(master.gstin):
        supplier_state = master.gstin[:2]  # type: ignore[index]
    buyer_state = master.buyer.state_code if master.buyer else None
    if printed and supplier_state and buyer_state:
        expected: TaxType = "intra_state" if supplier_state == buyer_state else "inter_state"
        label = {"intra_state": "CGST+SGST", "inter_state": "IGST"}
        check(
            "tax_type_matches_states",
            printed == expected,
            f"The invoice charges {label[printed]}, but the supplier (state {supplier_state}) and buyer "
            f"(state {buyer_state}) call for {label[expected]}. A GSTIN or a tax may be misread.",
            ["gstin", "buyer.gstin", "gst.cgst_rate", "gst.sgst_rate", "gst.igst_rate"],
        )
    if gst is not None and (gst.cgst_rate or gst.sgst_rate):
        check(
            "cgst_equals_sgst",
            gst.cgst_rate == gst.sgst_rate,
            f"CGST {gst.cgst_rate}% and SGST {gst.sgst_rate}% should be equal.",
            ["gst.cgst_rate", "gst.sgst_rate"],
        )

    # -- amounts ----------------------------------------------------------------
    for index, item in enumerate(master.line_items):
        if item.quantity is None or item.unit_price is None or item.amount is None:
            continue
        expected_amount = item.quantity * item.unit_price * (1 - (item.discount_percentage or 0) / 100)
        check(
            "line_arithmetic",
            _close(expected_amount, item.amount, pct=0.01, floor=1.0),
            f"Line {index + 1}: {item.quantity:g} x {item.unit_price:g}"
            + (f" less {item.discount_percentage:g}%" if item.discount_percentage else "")
            + f" is {expected_amount:,.2f}, not {item.amount:,.2f}.",
            [f"line_items.{index}.quantity", f"line_items.{index}.unit_price", f"line_items.{index}.amount"],
        )

    total = master.invoice.invoice_total
    items_amount = master.totals.items_amount
    if total and items_amount is not None:
        within = items_amount <= total * 1.02 + 5
        check(
            "items_within_total",
            within,
            f"The line amounts add up to {items_amount:,.2f}, more than the invoice total {total:,.2f}.",
            ["invoice.invoice_total", *(f"line_items.{i}.amount" for i in range(len(master.line_items)))],
        )
        rates = _line_rates(master)
        if within and rates is not None:
            charges = master.invoice.additional_charges
            extra = charges.freight_charge + charges.loading_charge + charges.other_charge.amount
            taxed = sum(
                (item.amount or 0) * (1 + rate / 100) for item, rate in zip(master.line_items, rates, strict=True)
            )
            # Charges are usually taxed at the invoice's rate; accept them taxed or not.
            top = max(rates, default=0)
            candidates = (taxed + extra, taxed + extra * (1 + top / 100))
            adds_up = any(_close(c, total, pct=0.02, floor=5.0) or abs(c - total) <= 1 for c in candidates)
            check(
                "total_adds_up",
                adds_up,
                f"Line amounts, charges and GST come to about {candidates[0]:,.2f}, "
                f"but the invoice total is {total:,.2f}.",
                ["invoice.invoice_total"],
            )

    for index, item in enumerate(master.line_items):
        if item.hsn_code:
            check(
                "hsn_format",
                len(item.hsn_code) in (4, 6, 8),
                f"Line {index + 1}: HSN/SAC {item.hsn_code} should have 4, 6 or 8 digits.",
                [f"line_items.{index}.hsn_code"],
            )

    # -- dates ------------------------------------------------------------------
    for path, printed_value in (unparsed or {}).items():
        check("date_readable", False, f"{path}: '{printed_value}' could not be read as a date.", [path])
    if master.invoice.invoice_date:
        invoice_date = date.fromisoformat(master.invoice.invoice_date)
        check(
            "invoice_date_plausible",
            GST_START <= invoice_date <= today,
            f"Invoice date {invoice_date.isoformat()} is "
            + ("before GST began (2017-07-01)." if invoice_date < GST_START else "in the future."),
            ["invoice.invoice_date"],
        )

    # -- e-way bill page ----------------------------------------------------------
    eway = master.eway
    if eway is not None:
        if eway.document_number and master.invoice.invoice_number:
            same = _plain(eway.document_number) == _plain(master.invoice.invoice_number)
            check(
                "eway_matches_invoice",
                same,
                f"The e-way bill is for document {eway.document_number}, not invoice {master.invoice.invoice_number}.",
                ["invoice.invoice_number", "eway.document_number"],
            )
        if eway.supplier_gstin and master.gstin:
            check(
                "eway_matches_invoice",
                eway.supplier_gstin == master.gstin,
                f"The e-way bill's supplier {eway.supplier_gstin} is not the invoice's {master.gstin}.",
                ["gstin", "eway.supplier_gstin"],
            )
        if eway.total_invoice_amount and total:
            check(
                "eway_matches_invoice",
                _close(eway.total_invoice_amount, total, pct=0.01, floor=1.0),
                f"The e-way bill's amount {eway.total_invoice_amount:,.2f} differs from the invoice total "
                f"{total:,.2f}.",
                ["invoice.invoice_total", "eway.total_invoice_amount"],
            )
    return checks


def _plain(value: str) -> str:
    return "".join(ch for ch in value.upper() if ch.isalnum())


def _line_rates(master: MasterInvoice) -> list[float] | None:
    """Each line's total GST rate, from the line or else the invoice; None if not known."""
    gst = master.gst
    invoice_rate = (gst.igst_rate or (gst.cgst_rate + gst.sgst_rate)) if gst else 0
    rates = []
    for item in master.line_items:
        line_rate = item.igst_rate or ((item.cgst_rate or 0) + (item.sgst_rate or 0))
        rate = line_rate or invoice_rate
        if not rate:
            return None
        rates.append(rate)
    return rates
