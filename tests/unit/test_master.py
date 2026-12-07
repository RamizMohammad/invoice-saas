"""The master format: built from an engine's reading, cross-checked, mapped to the API result."""

from __future__ import annotations

import copy
from datetime import date

from src.app.documents.results import corrected_master
from src.extraction.master.model import SCHEMA_VERSION, MasterInvoice
from src.extraction.models.invoice import InvoiceExtraction
from src.extraction.models.outcome import outcome_from_dict, outcome_to_dict
from src.extraction.utils.fix_invoice import post_process
from src.extraction.utils.gstin import calculate_gstin_checksum
from tests.fakes import FakeEngine, blocks

TODAY = date(2026, 12, 7)


def _gstin(first_14: str) -> str:
    return first_14 + calculate_gstin_checksum(first_14)


SUPPLIER = _gstin("27AAPFU0939F1Z")  # Maharashtra
BUYER_KA = _gstin("29AABCU9603R1Z")  # Karnataka
BUYER_MH = _gstin("27AABCU9603R1Z")  # Maharashtra


def consistent() -> dict:
    """An inter-state invoice whose numbers all agree: 2 lines, 18% IGST, freight."""
    data = blocks()
    data["invoice"].update(
        extracted_gstin=SUPPLIER, invoice_total=12095.0, invoice_date="05-11-2026", is_e_invoice=False
    )
    data["invoice"]["additional_charges"]["freight_charge"] = 250
    data["fs"]["fs_supplier_info"].update(supplier_gstin=SUPPLIER, supplier_pan="AAPFU0939F")
    data["fs"]["fs_buyer_info"].update(buyer_gstin=BUYER_KA, buyer_pan="AABCU9603R")
    data["fs"]["fs_consignee_info"].update(consignee_gstin=BUYER_KA)
    data["items"]["item_info"] = [
        {"serial_no": "1", "description": "Kraft 140 GSM", "quantity": 10, "unit": "kg", "unit_price": 500,
         "amount": 5000, "hsn_code": "4804.11", "igst_rate": 18},
        {"serial_no": "2", "description": "Kraft 120 GSM", "quantity": 10, "unit": "kg", "unit_price": 500,
         "amount": 5000, "hsn_code": "48041100", "igst_rate": 18},
    ]  # fmt: skip
    return data


async def _run(data: dict, **kwargs):
    output = await FakeEngine(output_blocks=data).extract(None)  # type: ignore[arg-type]
    return post_process(output, [], False, default_confidence=0.85, today=TODAY, **kwargs)


def _failed(outcome) -> set[str]:
    return {c["code"] for c in outcome.master["checks"] if not c["passed"]}


async def test_an_invoice_that_agrees_with_itself_passes_every_check():
    outcome = await _run(consistent())
    master = MasterInvoice.model_validate(outcome.master)
    assert master.schema_version == SCHEMA_VERSION
    assert _failed(outcome) == set()
    ran = {c.code for c in master.checks}
    assert {"gstin_valid", "pan_matches_gstin", "tax_type_matches_states", "line_arithmetic",
            "items_within_total", "total_adds_up", "hsn_format", "invoice_date_plausible"} <= ran  # fmt: skip
    assert not [w for w in outcome.warnings if w.code.startswith("check_")]
    # Derived values, in the master only.
    assert (master.supplier.state_code, master.supplier.state) == ("27", "Maharashtra")
    assert master.buyer.state == "Karnataka"
    assert master.gst.tax_type == "inter_state"
    assert master.totals.items_amount == 10000.0
    assert master.line_items[0].hsn_code == "480411"  # digits only


async def test_the_api_result_keeps_its_published_shape():
    outcome = await _run(consistent())
    assert set(outcome.result) == set(InvoiceExtraction.model_fields)
    assert "state_code" not in outcome.result["supplier"] and "tax_type" not in outcome.result["gst"]
    assert outcome.result["invoice"]["invoice_date"] == "2026-11-05"
    # The master travels from the extraction container to the app with the outcome.
    assert outcome_from_dict(outcome_to_dict(outcome)).master == outcome.master


async def test_igst_between_two_parties_in_one_state_is_doubted():
    data = consistent()
    data["fs"]["fs_buyer_info"]["buyer_gstin"] = BUYER_MH
    outcome = await _run(data)
    assert "tax_type_matches_states" in _failed(outcome)
    assert outcome.fields["gst.igst_rate"].confidence <= 0.5
    assert outcome.fields["buyer.gstin"].confidence <= 0.5
    warning = next(w for w in outcome.warnings if w.code == "check_tax_type_matches_states")
    assert "IGST" in warning.message and "CGST+SGST" in warning.message


async def test_a_misread_line_amount_is_doubted():
    data = consistent()
    data["items"]["item_info"][1]["amount"] = 500  # a dropped zero
    outcome = await _run(data)
    assert {"line_arithmetic", "total_adds_up"} <= _failed(outcome)
    row = outcome.line_items[1]
    assert row["amount"].confidence <= 0.5 and row["quantity"].confidence <= 0.5
    assert outcome.line_items[0]["amount"].confidence > 0.5  # the good line is left alone


async def test_lines_exceeding_the_total_and_bad_identities():
    data = consistent()
    data["invoice"]["invoice_total"] = 1209.5
    data["fs"]["fs_buyer_info"].update(buyer_gstin="29AABCU9603R1ZX", buyer_pan="AAAAA0000A")
    data["items"]["item_info"][0]["hsn_code"] = "48041"
    outcome = await _run(data)
    assert {"items_within_total", "gstin_valid", "hsn_format"} <= _failed(outcome)
    assert outcome.fields["invoice.invoice_total"].confidence <= 0.5
    assert outcome.line_items[0]["hsn_code"].confidence <= 0.5


async def test_unreadable_and_implausible_dates():
    data = consistent()
    data["invoice"]["invoice_date"] = "31/02/2026"  # no such day
    outcome = await _run(data)
    assert outcome.result["invoice"]["invoice_date"] is None
    check = next(c for c in outcome.master["checks"] if c["code"] == "date_readable")
    assert not check["passed"] and "31/02/2026" in check["message"]

    data = consistent()
    data["invoice"]["invoice_date"] = "05-11-2016"
    assert "invoice_date_plausible" in _failed(await _run(data))


async def test_an_eway_bill_for_another_invoice():
    data = consistent()
    data["fs"]["fs_eway_info"] = {
        "eway_bill_number": "3412 5678 9012",
        "document_number": "OTHER/99",
        "supplier_gstin": SUPPLIER,
        "total_invoice_amount": 12095.0,
    }
    outcome = await _run(data)
    assert outcome.master["eway"]["eway_bill_number"] == "341256789012"
    failed = [c for c in outcome.master["checks"] if c["code"] == "eway_matches_invoice" and not c["passed"]]
    assert len(failed) == 1 and "OTHER/99" in failed[0]["message"]


async def test_a_correction_updates_the_master_and_reruns_the_checks():
    data = consistent()
    data["fs"]["fs_buyer_info"]["buyer_gstin"] = BUYER_MH  # misread: IGST between one state's parties
    outcome = await _run(data)
    assert "tax_type_matches_states" in _failed(outcome)

    result = copy.deepcopy(outcome.result)
    result["buyer"]["gstin"] = BUYER_KA
    master = corrected_master(outcome.master, result)
    assert master["buyer"]["gstin"] == BUYER_KA and master["buyer"]["state"] == "Karnataka"
    assert not [c for c in master["checks"] if c["code"] == "tax_type_matches_states" and not c["passed"]]
