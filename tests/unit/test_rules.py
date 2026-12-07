"""light-ocr rules engine, on OCR output recorded from the real sidecar (tests/fixtures/ocr/)."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import httpx2
import pytest

from src.common.config import LightOcrSettings
from src.extraction.extract import InvoiceExtractor
from src.extraction.models.invoice import LineItem
from src.extraction.models.outcome import EngineError, ExtractionStatus, outcome_from_dict, outcome_to_dict
from src.extraction.rules.engine import LightOcrRulesEngine
from src.extraction.rules.invoice import amount, extract_blocks, fix_gstin, gstins_in, parse_date
from src.extraction.rules.ocr import MAX_IMAGE_SIDE, OcrClient, OcrLine, Page, group_rows, to_page_images
from src.extraction.utils.products import match_products, similarity
from src.extraction.utils.qr import FileProcessor
from tests.fakes import FakeEngine, request

FIXTURES = Path(__file__).parent.parent / "fixtures" / "ocr"
TODAY = date(2026, 12, 2)


def _pages(name: str) -> list[Page]:
    recorded = json.loads((FIXTURES / f"{name}.json").read_text())
    pages = []
    for number, lines in enumerate(recorded["pages"], start=1):
        ocr = [line for raw in lines if (line := OcrLine.from_json(raw, number))]
        page = Page(number, ocr, 1654.0, 2339.0)
        page.rows = group_rows(ocr, number)
        pages.append(page)
    return pages


def _sidecar(name: str, *, drop: str | None = None):
    """MockTransport answering like light-ocr with a recorded page (optionally without lines containing `drop`)."""
    recorded = json.loads((FIXTURES / f"{name}.json").read_text())["pages"]
    calls = iter(range(len(recorded)))

    def handler(_: httpx2.Request) -> httpx2.Response:
        lines = recorded[next(calls)]
        if drop:
            lines = [line for line in lines if drop not in line["text"]]
        return httpx2.Response(200, json={"lines": lines})

    return httpx2.MockTransport(handler)


def _engine(name: str, **kwargs) -> LightOcrRulesEngine:
    settings = LightOcrSettings(url="http://lightocr:3000")
    return LightOcrRulesEngine(settings, ocr=OcrClient(settings, transport=_sidecar(name, **kwargs)))


def _pdf(name: str) -> bytes:
    return (FIXTURES / f"{name}.pdf").read_bytes()


# -- parsers ----------------------------------------------------------------------------


def test_amounts_dates_and_gstins():
    assert amount("₹ 2,62,904.00") == 262904.0
    assert amount("62.160.00") == 62160.0  # a thousands comma OCR read as a dot
    assert amount("Rs. 500/-") == 500.0
    assert parse_date("12-Nov-2026", TODAY) == "2026-11-12"
    assert parse_date("03/11/2026", TODAY) == "2026-11-03"  # DD/MM, the Indian default
    assert parse_date("20.11.26", TODAY) == "2026-11-20"
    assert parse_date("November 5, 2026", TODAY) == "2026-11-05"
    assert fix_gstin("27ABCPG1234MIZ5") == "27ABCPG1234M1Z5"  # I read for 1 at position 13
    assert fix_gstin("Z7ABCPG1234M1Z5")[:2] == "27"
    assert gstins_in("GSTIN: 06AAACN4421K1ZQ  PAN: AAACN4421K") == ["06AAACN4421K1ZQ"]
    assert gstins_in("GSTIN 27ABCPG 1234M1Z5") == ["27ABCPG1234M1Z5"]


# -- the three recorded invoices -------------------------------------------------------------


def test_tally_layout_labels_above_values_and_side_by_side_parties():
    result = extract_blocks(_pages("tally"), reference=TODAY)
    invoice, fs, items = result.blocks["invoice"], result.blocks["fs"], result.blocks["items"]
    assert result.missing == []
    assert invoice["invoice_number"] == "SGPI/2026-27/0458"
    assert invoice["invoice_date"] == "2026-11-12"
    assert invoice["po_number"] == "PO-77812"
    assert invoice["invoice_total"] == 78234.0
    assert invoice["extracted_gstin"] == "27ABCPG1234M1Z5"
    assert invoice["transport_details"]["vehicle_number"] == "MH12AB4521"
    assert fs["fs_supplier_info"]["supplier_name"] == "SHREE GANESH PACKAGING INDUSTRIES"
    assert fs["fs_buyer_info"]["buyer_name"] == "ACME TRADERS PRIVATE LIMITED"
    assert fs["fs_consignee_info"]["consignee_name"] == "ACME TRADERS WAREHOUSE"
    assert fs["fs_supplimentry_info"]["isOrignalInvocie"] is True
    assert fs["fs_gst_info"]["gst_details"]["cgst"]["rate"] == 9.0
    assert fs["fs_signature_info"]["signatureSupplierName"] == "SHREE GANESH PACKAGING INDUSTRIES"
    rows = items["item_info"]
    assert [(r["quantity"], r["unit"], r["unit_price"], r["amount"], r["hsn_code"]) for r in rows] == [
        (1200.0, "NOS", 24.5, 29400.0, "48191010"),
        (350.0, "KG", 62.0, 21700.0, "48041100"),
        (400.0, "NOS", 38.0, 15200.0, "39191000"),
    ]
    assert rows[2]["description"].endswith("Brown, 3 layer, with logo print")  # wrapped line joined
    assert result.confidence["signature.is_signed"] == 0.3  # ink can't be read by rules


def _rows(name: str) -> list[tuple]:
    result = extract_blocks(_pages(name), reference=TODAY)
    assert result.missing == [], result.missing
    keys = ("description", "hsn_code", "quantity", "unit", "unit_price", "amount")
    return [tuple(row[k] for k in keys) for row in result.blocks["items"]["item_info"]]


def test_a_header_wrapped_over_two_lines():
    # "Unit / Price", "Taxable / Value", "GST / Rate" each on two lines; "Qty" and "UOM" on one.
    assert _rows("wrapped") == [
        ("Hex Bolt M12 x 50 GI", "73181500", 500.0, "PCS", 8.4, 4200.0),
        ("Spring Washer M12", "73182100", 1000.0, "PCS", 1.1, 1100.0),
    ]
    rows = extract_blocks(_pages("wrapped"), reference=TODAY).blocks["items"]["item_info"]
    assert rows[0]["igst_rate"] == 18.0  # the single GST Rate column, on an IGST invoice


def test_tight_columns_ocr_glued_together():
    # OCR reads the HSN and the quantity as one word ("39172390120").
    assert _rows("tight") == [
        ("PVC Conduit Pipe 25mm", "39172390", 120.0, "NOS", 45.0, 5400.0),
        ("PVC Bend 25mm", "39174000", 200.0, "NOS", 6.5, 1300.0),
    ]


def test_a_group_heading_over_tax_columns():
    # "IGST" over "Rate" and "Amt": the IGST rate is not the unit price, the IGST amount not the line amount.
    # With "Taxable Value" and "Total Amount" both printed, the taxable value is the line amount.
    rows = extract_blocks(_pages("grouped"), reference=TODAY).blocks["items"]["item_info"]
    assert [(r["quantity"], r["unit_price"], r["igst_rate"], r["amount"]) for r in rows] == [
        (50.0, 980.0, 12.0, 49000.0)
    ]


def test_inline_labels_freight_igst_and_eway_number():
    result = extract_blocks(_pages("simple"), reference=TODAY)
    invoice, fs = result.blocks["invoice"], result.blocks["fs"]
    assert result.missing == []
    assert (invoice["invoice_number"], invoice["invoice_date"], invoice["po_number"]) == (
        "NSW/1093",
        "2026-11-03",
        "4500098812",
    )
    assert invoice["invoice_total"] == 262904.0
    assert invoice["additional_charges"]["freight_charge"] == 4000.0
    assert invoice["transport_details"]["transporter_name"] == "VRL Logistics"
    assert invoice["transport_details"]["awb_number"] == "VRL884231"
    assert invoice["ewaybill_details"]["ewaybill_number"] == "341256789012"
    assert fs["fs_supplier_info"]["supplier_pan"] == "AAACN4421K"
    assert fs["fs_buyer_info"]["buyer_gstin"] == "27AAGFO2210R1ZB"
    assert fs["fs_gst_info"]["gst_details"]["igst"]["rate"] == 18.0
    assert [r["serial_no"] for r in result.blocks["items"]["item_info"]][1] == "2"


def test_einvoice_with_an_eway_bill_page():
    result = extract_blocks(_pages("einvoice"), reference=TODAY)
    invoice, fs = result.blocks["invoice"], result.blocks["fs"]
    assert result.missing == []
    assert invoice["is_e_invoice"] is True
    assert invoice["invoice_total"] == 62160.0  # OCR printed 62.160.00
    assert fs["fs_supplimentry_info"]["isQRPresent"] is True  # IRN printed
    assert fs["fs_eway_info"] == {
        "eway_bill_number": "221988334410",
        "eway_bill_date": "2026-11-20",
        "document_number": "BOA/24-25/771",
        "supplier_gstin": "33AAEFB5512C1Z9",
        "recipient_gstin": "36AACCL7790D1ZK",
        "dispatch_pincode": "600001",
        "delivery_pincode": "500081",
        "total_invoice_amount": 62160.0,
    }


# -- engine and fallback -------------------------------------------------------------------


async def test_rules_answer_without_gemini():
    gemini = FakeEngine("gemini")
    extractor = InvoiceExtractor([_engine("tally"), gemini], FileProcessor(pdf_dpi=100), default_confidence=0.85)
    outcome = await extractor.extract(request(file_bytes=_pdf("tally")))
    assert outcome.status is ExtractionStatus.SUCCESS
    assert outcome.engine == "lightocr" and gemini.calls == 0
    assert outcome.fields["invoice.invoice_number"].value == "SGPI/2026-27/0458"
    assert outcome.fields["invoice.invoice_number"].confidence > 0.9  # the OCR line's own confidence
    assert outcome.fields["signature.is_signed"].confidence == 0.3
    assert len(outcome.line_items) == 3


async def test_missing_fields_hand_off_to_gemini():
    gemini = FakeEngine("gemini")
    engine = _engine("simple", drop="Grand Total")  # no total on the page
    extractor = InvoiceExtractor([engine, gemini], FileProcessor(pdf_dpi=100), default_confidence=0.85)
    outcome = await extractor.extract(request(file_bytes=_pdf("simple")))
    assert outcome.engine == "gemini" and gemini.calls == 1
    assert outcome.attempts[0].error_code == "lightocr_incomplete"
    assert "invoice_total" in outcome.attempts[0].detail


async def test_without_gemini_a_partial_read_comes_back_for_review():
    engine = _engine("simple", drop="Grand Total")
    extractor = InvoiceExtractor([engine], FileProcessor(pdf_dpi=100), default_confidence=0.85)
    outcome = await extractor.extract(request(file_bytes=_pdf("simple")))
    assert outcome.status is ExtractionStatus.PARTIAL_SUCCESS
    assert outcome.engine == "lightocr"
    assert outcome.fields["invoice.invoice_number"].value == "NSW/1093"  # what was read is kept
    missing = [w for w in outcome.warnings if not w.code.startswith("check_")]
    assert [w.code for w in missing] == ["fields_not_found"]
    assert "invoice total" in missing[0].message
    assert outcome.attempts[0].error_code == "lightocr_incomplete"


async def test_when_gemini_fails_too_the_partial_read_is_returned():
    gemini = FakeEngine("gemini", raises=TimeoutError())
    engine = _engine("simple", drop="Grand Total")
    extractor = InvoiceExtractor([engine, gemini], FileProcessor(pdf_dpi=100), default_confidence=0.85)
    outcome = await extractor.extract(request(file_bytes=_pdf("simple")))
    assert outcome.status is ExtractionStatus.PARTIAL_SUCCESS and outcome.engine == "lightocr"
    assert [a.outcome for a in outcome.attempts] == ["error", "timeout"]


async def test_rows_that_overshoot_the_total_are_kept_but_sent_to_review():
    recorded = json.loads((FIXTURES / "simple.json").read_text())["pages"][0]
    # The Grand Total misread as 1.00: the rows now add up to more than the invoice.
    lines = []
    total_seen = False
    for line in recorded:
        if total_seen and re.fullmatch(r"[\d,]+\.\d{2}", line["text"]):
            line = {**line, "text": "1.00"}
            total_seen = False
        total_seen = total_seen or "Grand Total" in line["text"]
        lines.append(line)
    settings = LightOcrSettings(url="http://lightocr:3000")
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200, json={"lines": lines}))
    engine = LightOcrRulesEngine(settings, ocr=OcrClient(settings, transport=transport))
    outcome = await InvoiceExtractor([engine], FileProcessor(pdf_dpi=100), default_confidence=0.85).extract(
        request(file_bytes=_pdf("simple"))
    )
    assert outcome.status is ExtractionStatus.PARTIAL_SUCCESS
    assert "line_items_unverified" in [w.code for w in outcome.warnings]
    assert outcome.line_items and all(
        cell.confidence <= 0.3
        for row in outcome.line_items
        for name, cell in row.items()
        if cell.value not in (None, "")
    )


async def test_unreadable_scan_and_sidecar_errors_raise(monkeypatch):
    monkeypatch.setattr("src.extraction.rules.ocr.BUSY_RETRY_SECONDS", 0.3)
    blurry = httpx2.MockTransport(
        lambda _: httpx2.Response(
            200, json={"lines": [{"text": "smudge", "confidence": 0.2, "box": [{"x": 0, "y": 0}] * 4}]}
        )
    )
    settings = LightOcrSettings(url="http://lightocr:3000")
    with pytest.raises(EngineError) as unreadable:
        await LightOcrRulesEngine(settings, ocr=OcrClient(settings, transport=blurry)).extract(
            request(file_bytes=_pdf("simple"))
        )
    assert unreadable.value.error_code == "lightocr_unreadable"

    down = httpx2.MockTransport(lambda _: httpx2.Response(500, text="boom"))
    with pytest.raises(EngineError) as failed:
        await LightOcrRulesEngine(settings, ocr=OcrClient(settings, transport=down)).extract(
            request(file_bytes=_pdf("simple"))
        )
    assert failed.value.error_code == "lightocr_http_error"


def _sideways(lines: list[dict]) -> list[dict]:
    """The same lines as OCR reports them on a page lying on its side: tall boxes, garbled text."""
    turned = []
    for line in lines:
        box = [{"x": p["y"], "y": p["x"]} for p in line["box"]]
        turned.append({**line, "text": line["text"][::2], "confidence": 0.6, "box": box})
    return turned


async def test_a_sideways_page_is_turned_and_the_best_reading_kept():
    upright = json.loads((FIXTURES / "simple.json").read_text())["pages"][0]
    readings = iter([_sideways(upright), upright, _sideways(upright)])  # as sent, turned 90, turned 270
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"lines": next(readings)})

    settings = LightOcrSettings(url="http://lightocr:3000")
    engine = LightOcrRulesEngine(settings, ocr=OcrClient(settings, transport=httpx2.MockTransport(handler)))
    output = await engine.extract(request(file_bytes=_pdf("simple")))
    assert len(seen) == 3
    assert output.blocks["invoice"]["invoice_number"] == "NSW/1093"


async def test_an_upright_page_is_read_once():
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return httpx2.Response(200, json={"lines": json.loads((FIXTURES / "simple.json").read_text())["pages"][0]})

    settings = LightOcrSettings(url="http://lightocr:3000")
    await LightOcrRulesEngine(settings, ocr=OcrClient(settings, transport=httpx2.MockTransport(handler))).extract(
        request(file_bytes=_pdf("simple"))
    )
    assert len(calls) == 1


async def test_a_restarting_sidecar_is_waited_for():
    recorded = json.loads((FIXTURES / "simple.json").read_text())["pages"][0]
    answers = iter(["refused", 500, 503, 200])

    def handler(request: httpx2.Request) -> httpx2.Response:
        answer = next(answers)
        if answer == "refused":
            raise httpx2.ConnectError("connection refused", request=request)
        if answer == 500:
            return httpx2.Response(500, json={"error": "engine_exited"})
        if answer == 503:
            return httpx2.Response(503, text="starting")
        return httpx2.Response(200, json={"lines": recorded})

    settings = LightOcrSettings(url="http://lightocr:3000")
    output = await LightOcrRulesEngine(
        settings, ocr=OcrClient(settings, transport=httpx2.MockTransport(handler))
    ).extract(request(file_bytes=_pdf("simple")))
    assert output.blocks["invoice"]["invoice_number"] == "NSW/1093"


def _jpeg_with_orientation(width: int, height: int, orientation: int) -> bytes:
    import cv2
    import numpy as np

    image = np.full((height, width, 3), 255, np.uint8)
    cv2.rectangle(image, (0, 0), (width // 10, height // 10), (0, 0, 0), -1)  # mark the top-left corner
    jpeg = cv2.imencode(".jpg", image)[1].tobytes()
    tiff = b"II*\x00\x08\x00\x00\x00" + b"\x01\x00" + b"\x12\x01\x03\x00\x01\x00\x00\x00"
    tiff += orientation.to_bytes(2, "little") + b"\x00\x00" + b"\x00\x00\x00\x00"
    app1 = b"Exif\x00\x00" + tiff
    return jpeg[:2] + b"\xff\xe1" + (len(app1) + 2).to_bytes(2, "big") + app1 + jpeg[2:]


def test_phone_photos_are_turned_upright_and_shrunk():
    import cv2
    import numpy as np

    # A 12 MP photo stored landscape, tagged "rotate 90 clockwise to view" (EXIF orientation 6).
    [(page, mime)] = to_page_images(_jpeg_with_orientation(4032, 3024, 6), "image/jpeg", dpi=200, max_pages=15)
    image = cv2.imdecode(np.frombuffer(page, np.uint8), cv2.IMREAD_COLOR)
    height, width = image.shape[:2]
    assert mime == "image/png"
    assert height > width and max(height, width) == MAX_IMAGE_SIDE

    [(small, _)] = to_page_images(_jpeg_with_orientation(800, 600, 1), "image/jpeg", dpi=200, max_pages=15)
    assert cv2.imdecode(np.frombuffer(small, np.uint8), cv2.IMREAD_COLOR).shape[:2] == (600, 800)


@pytest.mark.parametrize(
    "label", ["Invoice No.", "Inv. No.", "INV.NO.", "Bill No.", "Voucher No.", "Serial No. of Invoice", "Invoice #"]
)
def test_invoice_number_labels(label):
    from src.extraction.rules.invoice import LABELS

    assert LABELS["invoice_number"].search(label)


@pytest.mark.parametrize("label", ["Buyer's Order No.", "Delivery Note No.", "Dispatch Doc No."])
def test_other_references_are_not_invoice_numbers(label):
    from src.extraction.rules.invoice import LABELS

    assert not LABELS["invoice_number"].search(label)


# -- product matching -------------------------------------------------------------------------


def test_products_match_by_id_then_msn_then_description():
    items = [
        LineItem(description="Corrugated Box 5 Ply 624935", quantity=1200, unit="NOS", unit_price=24.5),
        LineItem(description="BOPP Tape MSNR50NEOXR251 48mm", quantity=400, unit_price=38),
        LineItem(description="Kraft Paper Roll 120 GSM", quantity=350, unit_price=62, hsn_code="48041100"),
        LineItem(description="Something not ordered", quantity=1),
    ]
    products = [
        {"product_id": "624935", "product_name": "Box", "qty": 1200, "unit": "nos"},
        {"product_id": "700001", "product_name": "Tape", "msn_no": "msnr50neoxr251", "qty": 500},
        {"product_id": "700002", "product_name": "Kraft paper roll 120gsm", "qty": 350, "hsn_code": "48041100"},
        {"product_id": "700003", "product_name": "Stretch film", "qty": 10},
    ]
    rows, summary = match_products(items, products)
    assert [(r.product_id, r.identified_through, r.match_status) for r in rows] == [
        ("624935", "SpoItemID", True),
        ("700001", "MSN", False),
        ("700002", "Description", True),
        (None, None, False),
    ]
    assert rows[1].match_remark == "quantity 400 on the invoice, 500 in the list"
    assert summary == {
        "products_provided": 4,
        "items_matched": 3,
        "items_matched_by_quantity": "2/4",
        "unmatched_product_ids": ["700003"],
    }
    assert similarity("Kraft Paper Roll 120 GSM", "kraft paper roll") > 0.55


async def test_products_flow_into_the_outcome():
    extractor = InvoiceExtractor([_engine("tally")], FileProcessor(pdf_dpi=100), default_confidence=0.85)
    products = [{"product_id": "900111", "product_name": "Kraft Paper Roll 120 GSM", "qty": 350}]
    outcome = await extractor.extract(request(file_bytes=_pdf("tally"), products=products))
    matched = [row for row in outcome.line_items if row["product_id"].value]
    assert [row["product_id"].value for row in matched] == ["900111"]
    assert outcome.result["product_match"]["items_matched"] == 1


# -- the wire format between the app and the extraction container -------------------------------


async def test_outcome_round_trips_as_json():
    extractor = InvoiceExtractor([_engine("einvoice")], FileProcessor(pdf_dpi=100), default_confidence=0.85)
    outcome = await extractor.extract(request(file_bytes=_pdf("einvoice")))
    back = outcome_from_dict(json.loads(json.dumps(outcome_to_dict(outcome))))
    assert back.fields == outcome.fields
    assert back.line_items == outcome.line_items
    assert back.result == outcome.result
    assert back.attempts[0].engine == "lightocr"
    assert back.result["eway"]["eway_bill_number"] == "221988334410"
