"""Small in-memory test files, generated so tests carry no binary fixtures."""

from __future__ import annotations

import pymupdf


def make_pdf(*lines: str, pages: int = 1) -> bytes:
    document = pymupdf.open()
    for page_number in range(pages):
        page = document.new_page()
        text = "\n".join(lines) if lines else "Tax Invoice"
        page.insert_text((72, 72), f"{text}\nPage {page_number + 1}")
    data = document.tobytes()
    document.close()
    return data


def make_png(width: int = 40, height: int = 20) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixmap.clear_with(255)
    return pixmap.tobytes("png")


def make_einvoice_qr_png(**fields: object) -> bytes:
    """A GST e-invoice QR: a JWT whose `data` claim is the IRP's signed JSON."""
    import io
    import json

    import jwt
    import segno

    payload = {
        "SellerGstin": "27AAPFU0939F1ZV",
        "BuyerGstin": "29AABCU9603R1ZM",
        "DocNo": "INV/QR/001",
        "DocDt": "05/11/2026",
        "TotInvVal": 11800.0,
        "Irn": "a" * 64,
        **fields,
    }
    token = jwt.encode({"data": json.dumps(payload)}, "test-signing-key-test-signing-key", algorithm="HS256")
    buffer = io.BytesIO()
    segno.make(token, error="m").save(buffer, kind="png", scale=6, border=4)
    return buffer.getvalue()


def make_pdf_with_image(image: bytes, *lines: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "\n".join(lines) if lines else "Tax Invoice")
    page.insert_image(pymupdf.Rect(300, 480, 540, 720), stream=image)
    data = document.tobytes()
    document.close()
    return data


def make_xlsx(rows: list[list[object]], title: str = "Statement") -> bytes:
    import io

    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


STATEMENT_ROWS: list[list[object]] = [
    ["Account Name", "ACME TRADERS"],
    ["Account No", "XXXX1234"],
    ["Date", "Narration", "Ref", "Withdrawal", "Deposit", "Balance"],
    ["01/10/2026", "Opening Balance", "", "", "", 10000],
    ["03/10/2026", "NEFT-ABC LTD", "UTR001", "", 5000, 15000],
    ["05/10/2026", "UPI-RENT", "UTR002", 2000, "", 13000],
]
