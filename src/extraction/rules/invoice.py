"""
Invoice fields from OCR rows, by rule: the light-ocr engine's extraction step.

The output is the same three blocks Gemini returns for the invoice prompts
(src/extraction/schemas/invoice.py), so post-processing doesn't care which
engine read the document:

  invoice  header: number, date, PO, total, charges, transport, e-way bill
  fs       parties (supplier / bill-to / ship-to), copy flags, GST rates,
           signatory name, e-way bill page
  items    the line-item table, row by row

Labels are found the way the prompts describe: the value sits INLINE (right of
the label, same row) or in the COLUMN directly below it. Each value keeps the
OCR confidence of the line it came from, reported per output field path.

What rules can't see: ink. isSigned / isStamped / isStampedSigned are left
False with a low confidence, so reviewers check them.

extract_blocks() returns `missing`: the required fields it couldn't find
(invoice number, total, supplier GSTIN, line items). The engine hands the
document to Gemini when that list isn't empty.
"""

from __future__ import annotations

import contextlib
import itertools
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from src.extraction.rules.ocr import OcrLine, Page, Row

NOT_SEEN_CONFIDENCE = 0.3  # values rules cannot read (ink signatures and stamps)

# -- patterns ----------------------------------------------------------------

_GSTIN_LOOSE = re.compile(
    r"(?<![A-Z0-9])([0-9OISBZG]{2}[A-Z0-9]{5}[0-9OISBZG]{4}[A-Z0-9][A-Z0-9][Z2][A-Z0-9])(?![A-Z0-9])"
)
_PAN = re.compile(r"(?<![A-Z0-9])([A-Z]{5}[0-9]{4}[A-Z])(?![A-Z0-9])")
_AMOUNT = re.compile(
    r"(?<![\d.])(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?:\s*/-)?(?![\d])", re.I
)
# The whole number as printed, so amount() can repair OCR separator slips ("62.160.00").
_AMOUNT_SPAN = re.compile(r"((?:₹|rs\.?|inr)?\s*\d[\d,.]*\d|\d)", re.I)
_PERCENT = re.compile(r"(\d{1,2}(?:\.\d{1,2})?)\s*%")
_PINCODE = re.compile(r"(?<!\d)([1-9]\d{5})(?!\d)")
_EWB = re.compile(r"(?<!\d)(\d{4}\s?\d{4}\s?\d{4})(?!\d)")
_IRN = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", re.I)
_VEHICLE = re.compile(r"\b([A-Z]{2}\s?-?\d{1,2}\s?-?[A-Z]{0,3}\s?-?\d{3,4})\b")
_DOC_NO = re.compile(r"^[A-Z0-9][A-Z0-9/\-._#]{0,40}$", re.I)
_REF = re.compile(r"((?=[A-Z0-9/\-._#]*\d)[A-Z0-9][A-Z0-9/\-._#]{0,40})", re.I)  # a document number: has a digit
_COMPANY = re.compile(
    r"\b(pvt|private|ltd|limited|llp|industries|enterprises?|traders?|corporation|company|co\.|inc|"
    r"agencies|associates|solutions|exports?|impex|udyog|works|mills)\b",
    re.I,
)

_MONTHS = {
    m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)
}
_DATE_PATTERNS = [
    re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)"),  # 2026-11-05
    re.compile(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})(?!\d)"),  # 05/11/2026
    re.compile(r"(?<!\d)(\d{1,2})[\s\-./]*([A-Za-z]{3,9})[\s\-.,/]*(\d{2,4})(?!\d)"),  # 05-Nov-2026
    re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b"),  # November 5, 2026
]

LABELS = {
    "invoice_number": re.compile(
        r"\b(?:tax\s+)?(?:invoice|inv|bill)\.?\s*(?:no|number|num|#|id)\b\.?|\bdocument\s*no\b\.?|\binvoice\s*#"
        r"|\bvoucher\s*(?:no|number)\b\.?|\bserial\s+no\.?\s+of\s+invoice\b",
        re.I,
    ),
    "invoice_date": re.compile(
        r"\b(?:invoice|inv|bill)\s*date\b|\bdate\s+of\s+invoice\b|\binvoice\s+dated\b|\bdated(?:\s+on)?\b|^date\b", re.I
    ),
    "po_number": re.compile(
        r"\b(?:customer\s+)?(?:p\.?\s*o\.?|purchase\s+order|buyer'?s?\s+order|order)\s*(?:no|number|#)\b\.?|\bpo#",
        re.I,
    ),
    "total": re.compile(
        r"\b(?:grand\s+total|total\s+amount|net\s+amount|amount\s+payable|total\s+payable|"
        r"total\s+invoice\s+(?:value|amount)|invoice\s+(?:total|value)|net\s+payable)\b",
        re.I,
    ),
    "plain_total": re.compile(r"^\s*total\b", re.I),
    "freight": re.compile(r"\bfreight\b", re.I),
    "loading": re.compile(r"\b(?:un)?loading\b", re.I),
    "other_charge": re.compile(r"^\s*(insurance|packing|packaging|handling|p\s*&\s*f)\b", re.I),
    "transporter": re.compile(r"\btransport(?:er)?(?:\s+name|\s+company)?\b", re.I),
    "vehicle": re.compile(r"\b(?:vehicle|veh\.?|regd\.?)\s*(?:no|number)\b\.?|\bvehicle\b", re.I),
    "awb": re.compile(r"\b(?:gr|lr|docket|awb|consignment)\s*(?:no|number)?\b\.?", re.I),
    "ewaybill": re.compile(r"\b(?:e\s*-?\s*way\s*bill|ewb)\s*(?:no|number)?\b\.?", re.I),
    "ewaybill_date": re.compile(r"\b(?:e\s*-?\s*way\s*bill\s*date|ewb\s*date|generated\s+(?:date|on))\b", re.I),
    "pan": re.compile(r"\bpan(?:\s*no|\s*/\s*it\s*no)?\b\.?", re.I),
    "bill_to": re.compile(
        r"\b(?:bill(?:ed)?\s*to|buyer\b(?!'?s\b)(?!\s*'?s?\s*order)|details\s+of\s+receiver|sold\s+to)\b", re.I
    ),
    "ship_to": re.compile(r"\b(?:ship(?:ped)?\s*to|consignee|details\s+of\s+consignee|deliver(?:y)?\s+to)\b", re.I),
    "signatory": re.compile(r"^\s*(?:for\s+and\s+on\s+behalf\s+of|for)\s+(.{3,})$", re.I),
}

_ITEM_HEADERS: list[tuple[str, re.Pattern[str]]] = [
    ("serial_no", re.compile(r"^(?:s\.?\s*no\.?|sr\.?\s*(?:no\.?)?|s[il1]\.?\s*(?:no\.?)?|#|no\.?)$", re.I)),
    ("hsn_code", re.compile(r"\b(?:hsn|sac|tariff|hs\s*code)\b", re.I)),
    ("item_code", re.compile(r"\b(?:item\s*code|part\s*no|sku|article|art\.?\s*no|style|cat\.?\s*no|ean)\b", re.I)),
    ("discount_percentage", re.compile(r"\bdisc", re.I)),
    ("cgst_rate", re.compile(r"\bcgst\b", re.I)),
    ("sgst_rate", re.compile(r"\b(?:sgst|utgst)\b", re.I)),
    ("igst_rate", re.compile(r"\bigst\b", re.I)),
    # One "GST Rate" / "Tax %" column; split into CGST+SGST or IGST from what the invoice charges.
    ("gst_rate", re.compile(r"\b(?:gst|tax)\s*(?:rate|%)|^gst$", re.I)),
    ("quantity", re.compile(r"\b(?:qty|quantity|qnty)\b", re.I)),
    ("unit", re.compile(r"^(?:unit|uom|per)$", re.I)),
    ("unit_price", re.compile(r"\b(?:rate|price|unit\s*price|mrp)\b", re.I)),
    ("amount", re.compile(r"\b(?:amount|value|total|taxable)\b", re.I)),
    (
        "description",
        re.compile(r"\b(?:description|particulars|item|goods|product|material|services?|name)\b", re.I),
    ),
]
_TABLE_END = re.compile(
    r"\b(?:sub\s*total|total|taxable\s+value|amount\s+in\s+words|amount\s+chargeable|grand)\b", re.I
)


# A value ends where the next label on the same OCR line starts ("VRL Logistics  LR No: VRL884231").
_NEXT_LABEL = re.compile(
    r"\s{1,}(?=(?:lr|gr|awb|docket|vehicle|transporter|e-?way|ewb|gstin|pan|state|invoice|inv\.?|bill|date|dated|"
    r"po|p\.o\.|order|ack|irn|place\s+of\s+supply|mode)\b\s*(?:no\b|number|date|name|:|#|\.))",
    re.I,
)


# -- small parsers -------------------------------------------------------------


def amount(value: str | None) -> float | None:
    if not value:
        return None
    # OCR reads some thousands commas as dots: "62.160.00" is 62,160.00.
    value = re.sub(
        r"(?<!\d)(\d{1,3}(?:[.,]\d{2,3})+)\.(\d{2})(?!\d)",
        lambda m: m.group(1).replace(".", ",") + "." + m.group(2),
        value,
    )
    found = [m.group(1) for m in _AMOUNT.finditer(value)]
    if not found:
        return None
    try:
        return float(found[-1].replace(",", ""))
    except ValueError:
        return None


def fix_gstin(candidate: str) -> str:
    """OCR confusions by position, per the prompts: digits at 1-2, 8-11 and 13, letters at 3-7 and 12, Z at 14."""
    to_digit = str.maketrans({"O": "0", "I": "1", "B": "8", "S": "5", "G": "6", "Z": "2"})
    to_letter = str.maketrans({"0": "O", "1": "I", "8": "B", "5": "S", "6": "G", "2": "Z"})
    c = list(candidate.upper())
    for i in (0, 1, 7, 8, 9, 10):
        c[i] = c[i].translate(to_digit)
    for i in (2, 3, 4, 5, 6, 11):
        c[i] = c[i].translate(to_letter)
    c[12] = c[12].translate(str.maketrans({"I": "1", "L": "1", "S": "5", "O": "0"}))  # entity code: 1/I, 5/S
    c[13] = "Z"
    return "".join(c)


def gstins_in(text: str) -> list[str]:
    """GSTINs in a line: whole tokens, plus a GSTIN OCR split in two ("27ABCPG 1234M1Z5")."""
    tokens = [t for t in re.split(r"[\s:;,|()]+", text.upper()) if t]
    found: list[str] = []
    for i, token in enumerate(tokens):
        for candidate in (token, token + tokens[i + 1] if i + 1 < len(tokens) else ""):
            if len(candidate) == 15 and _GSTIN_LOOSE.fullmatch(candidate):
                gstin = fix_gstin(candidate)
                if gstin not in found:
                    found.append(gstin)
                break
    return found


def parse_date(value: str | None, reference: date) -> str | None:
    """Any common invoice date format -> YYYY-MM-DD. DD/MM first; the reference date settles ambiguity."""
    if not value:
        return None
    for index, pattern in enumerate(_DATE_PATTERNS):
        m = pattern.search(value)
        if not m:
            continue
        a, b, c = m.groups()
        candidates: list[tuple[int, int, int]] = []
        try:
            if index == 0:
                candidates = [(int(a), int(b), int(c))]
            elif index == 1:
                year = int(c) + (2000 if len(c) == 2 else 0)
                candidates = [(year, int(b), int(a)), (year, int(a), int(b))]
            elif index == 2:
                month = _MONTHS.get(b[:3].lower())
                if not month:
                    continue
                candidates = [(int(c) + (2000 if len(c) == 2 else 0), month, int(a))]
            else:
                month = _MONTHS.get(a[:3].lower())
                if not month:
                    continue
                candidates = [(int(c), month, int(b))]
        except ValueError:
            continue
        valid = []
        for y, mo, d in candidates:
            with contextlib.suppress(ValueError):
                valid.append(date(y, mo, d))
        if valid:
            best = valid[0] if len(valid) == 1 else min(valid, key=lambda d: abs((d - reference).days))
            # DD/MM is the Indian default; only switch when it's clearly the closer reading.
            if len(valid) == 2 and abs((valid[0] - reference).days) <= 400:
                best = valid[0]
            return best.isoformat()
    return None


# -- document --------------------------------------------------------------------


@dataclass
class Found:
    value: Any
    confidence: float
    row: Row | None = None


@dataclass
class Doc:
    pages: list[Page]
    rows: list[Row] = field(init=False)

    def __post_init__(self) -> None:
        self.rows = [row for page in self.pages for row in page.rows]
        for index, row in enumerate(self.rows):
            row.index = index

    @property
    def text(self) -> str:
        return "\n".join(row.text for row in self.rows)

    def below(self, row: Row, cell: OcrLine, *, max_rows: int = 2) -> list[tuple[Row, OcrLine]]:
        """Cells in the next rows that sit in the same column as `cell`."""
        out = []
        for nxt in self.rows[row.index + 1 : row.index + 1 + max_rows]:
            if nxt.page != row.page:
                break
            for c in nxt.cells:
                overlap = min(c.x1, cell.x1 + (cell.x1 - cell.x0)) - max(c.x0, cell.x0)
                if overlap > 0 or abs(c.x0 - cell.x0) < cell.height * 2:
                    out.append((nxt, c))
                    break
        return out

    def labelled(
        self,
        label: re.Pattern[str],
        accept: re.Pattern[str] | None = None,
        *,
        rows: list[Row] | None = None,
        exclude: re.Pattern[str] | None = None,
        last: bool = False,
    ) -> Found | None:
        """The value next to a label: rest of the label's cell, the cells to its right, else the cell below."""
        hits: list[Found] = []
        for row in rows if rows is not None else self.rows:
            for position, cell in enumerate(row.cells):
                m = label.search(cell.text)
                if not m or (exclude and exclude.search(cell.text[max(0, m.start() - 14) : m.end() + 2])):
                    continue
                candidates: list[tuple[str, float, Row]] = []
                rest = _NEXT_LABEL.split(cell.text[m.end() :], maxsplit=1)[0].lstrip(" :.-#\t")
                if rest:
                    candidates.append((rest, cell.confidence, row))
                for right in row.cells[position + 1 : position + 3]:
                    candidates.append((right.text.lstrip(" :.-"), right.confidence, row))
                for nxt, below in self.below(row, cell):
                    candidates.append((below.text.lstrip(" :.-"), below.confidence, nxt))
                for text, confidence, source in candidates:
                    text = text.strip()
                    if not text or LABELS["invoice_date"].fullmatch(text):
                        continue
                    if accept is None:
                        hits.append(Found(text, confidence, source))
                        break
                    found = accept.search(text)
                    if found:
                        hits.append(Found(found.group(found.lastindex or 0), confidence, source))
                        break
                if hits and not last:
                    return hits[0]
        return hits[-1] if hits else None


# -- extraction ------------------------------------------------------------------


@dataclass
class RulesResult:
    blocks: dict[str, dict[str, Any]]
    confidence: dict[str, float]
    missing: list[str]


def extract_blocks(pages: list[Page], *, reference: date, excluded_pans: list[str] | None = None) -> RulesResult:
    doc = Doc(pages)
    conf: dict[str, float] = {}
    excluded = [pan.upper() for pan in excluded_pans or []]
    text_all = doc.text

    def keep(path: str, found: Found | None) -> Any:
        if found is None or found.value in (None, ""):
            return None
        conf[path] = round(found.confidence, 4)
        return found.value

    # -- sections: where the bill-to / ship-to blocks start ----------------------
    first_page = [row for row in doc.rows if row.page == 1]
    bill_row = next((row for row in first_page if LABELS["bill_to"].search(row.text)), None)
    ship_row = next((row for row in first_page if LABELS["ship_to"].search(row.text)), None)
    party_start = min((row.index for row in (bill_row, ship_row) if row is not None), default=None)
    header_rows = first_page[:party_start] if party_start else first_page[: max(8, len(first_page) // 4)]

    # -- GSTINs --------------------------------------------------------------------
    def gstin_rows(rows: list[Row]) -> list[tuple[str, Row]]:
        out = []
        for row in rows:
            for g in gstins_in(row.text):
                if not any(pan in g for pan in excluded):
                    out.append((g, row))
        return out

    all_gstins = gstin_rows(doc.rows)
    header_gstins = gstin_rows(header_rows)
    supplier_gstin = header_gstins[0] if header_gstins else (all_gstins[0] if all_gstins else None)

    # -- parties ---------------------------------------------------------------------
    def party_block(start: Row | None, label: re.Pattern[str], stop: Row | None) -> dict[str, Found | None]:
        if start is None:
            return {}
        label_cell = next((c for c in start.cells if label.search(c.text)), start.cells[0])
        x0, x1 = label_cell.x0, label_cell.x0 + max(label_cell.x1 - label_cell.x0, 0.45 * pages[0].width)
        beside = next(
            (
                c
                for c in start.cells
                if c.x0 > label_cell.x0 + 20 and (LABELS["ship_to"].search(c.text) or LABELS["bill_to"].search(c.text))
            ),
            None,
        )
        if beside is not None:  # bill-to and ship-to side by side: stop at the neighbour's column
            x1 = min(x1, beside.x0 - 5)
        if stop is not None and stop is not start and stop.y > start.y:
            stop_cell = next(
                (c for c in stop.cells if LABELS["ship_to"].search(c.text) or LABELS["bill_to"].search(c.text)), None
            )
            if stop_cell is not None and stop_cell.x0 > label_cell.x0 + 20:
                x1 = min(x1, stop_cell.x0 - 5)
        lines: list[OcrLine] = []
        rest = label.split(label_cell.text, maxsplit=1)[-1].lstrip(" :.-()") if label.search(label_cell.text) else ""
        rest = re.sub(r"^\(?\s*(?:bill|ship)\s*to\s*\)?\s*:?", "", rest, flags=re.I).strip()
        if rest:
            lines.append(
                OcrLine(rest, label_cell.confidence, label_cell.x0, label_cell.y0, label_cell.x1, label_cell.y1)
            )
        for row in doc.rows[start.index + 1 : start.index + 9]:
            if row.page != start.page or _TABLE_HEADER_HINT.search(row.text):
                break
            cells = [c for c in row.cells if c.x0 >= x0 - 10 and c.x0 < x1]
            if not cells:
                continue
            if (
                stop is not None
                and row.index >= stop.index
                and stop is not start
                and any(LABELS["ship_to"].search(c.text) or LABELS["bill_to"].search(c.text) for c in cells)
            ):
                break
            lines.extend(cells)
        name = gst = pan = None
        address: list[OcrLine] = []
        for line in lines:
            g = gstins_in(line.text)
            if g and gst is None:
                gst = Found(g[0], line.confidence)
                continue
            p = _PAN.search(line.text.upper()) if LABELS["pan"].search(line.text) else None
            if p and pan is None:
                pan = Found(p.group(1), line.confidence)
                continue
            if re.search(r"\b(state|phone|ph|mob|mobile|email|e-mail|contact|place\s+of\s+supply)\b", line.text, re.I):
                continue
            if name is None:
                name = Found(re.sub(r"^(?:m/s\.?|name\s*:)\s*", "", line.text, flags=re.I).strip(), line.confidence)
            elif len(address) < 4:
                address.append(line)
        result: dict[str, Found | None] = {"name": name, "gstin": gst, "pan": pan}
        if address:
            result["address"] = Found(
                ", ".join(a.text.strip(" ,") for a in address), min(a.confidence for a in address)
            )
        return result

    buyer = party_block(bill_row, LABELS["bill_to"], ship_row)
    consignee = party_block(ship_row, LABELS["ship_to"], None if ship_row is bill_row else bill_row)
    if not consignee:
        consignee = dict(buyer)

    supplier_name = None
    for row in header_rows:
        for cell in row.cells:
            if _COMPANY.search(cell.text) and not re.search(r"invoice|gstin|bill|pan\b", cell.text, re.I):
                supplier_name = Found(cell.text.strip(), cell.confidence, row)
                break
        if supplier_name:
            break
    if supplier_name is None and header_rows:
        tallest = max(
            (c for r in header_rows for c in r.cells if not re.search(r"invoice|gstin", c.text, re.I)),
            key=lambda c: c.height,
            default=None,
        )
        if tallest is not None:
            supplier_name = Found(tallest.text.strip(), tallest.confidence)
    supplier_address: Found | None = None
    if supplier_name is not None and supplier_name.row is not None:
        addr = []
        for row in doc.rows[supplier_name.row.index + 1 : supplier_name.row.index + 5]:
            if row.page != 1 or (party_start is not None and row.index >= party_start):
                break
            cell = row.cells[0]
            if gstins_in(cell.text) or re.search(
                r"\b(invoice|gstin|pan|phone|email|tax|vehicle|order|dispatch|dated?|no\.)\b", cell.text, re.I
            ):
                continue
            addr.append(cell)
        if addr:
            supplier_address = Found(", ".join(a.text.strip(" ,") for a in addr), min(a.confidence for a in addr))
    supplier_pan_found = doc.labelled(LABELS["pan"], _PAN, rows=header_rows)
    supplier_pan = supplier_pan_found.value if supplier_pan_found else None
    if supplier_pan is None and supplier_gstin:
        supplier_pan = supplier_gstin[0][2:12]

    def pan_for(party: dict[str, Found | None]) -> Found | None:
        if party.get("pan"):
            return party["pan"]
        g = party.get("gstin")
        return Found(g.value[2:12], g.confidence) if g else None

    # -- header fields ------------------------------------------------------------------
    not_ewb = re.compile(r"e\s*-?\s*way|ewb|order|p\.?o\b|challan|delivery|dispatch", re.I)
    invoice_number = doc.labelled(LABELS["invoice_number"], _REF, exclude=not_ewb)
    if invoice_number and not re.search(r"\d", invoice_number.value):
        invoice_number = None
    reference_iso = reference
    date_found = doc.labelled(
        LABELS["invoice_date"], exclude=re.compile(r"e\s*-?\s*way|ewb|due|order|p\.?o\b|ack", re.I)
    )
    invoice_date = parse_date(date_found.value, reference_iso) if date_found else None
    if invoice_date is None:  # first date anywhere in the header
        for row in header_rows:
            if d := parse_date(row.text, reference_iso):
                invoice_date, date_found = d, Found(d, row.confidence, row)
                break
    po = doc.labelled(LABELS["po_number"], _REF)
    if po and not re.search(r"\d", po.value):
        po = None

    total = doc.labelled(LABELS["total"], _AMOUNT_SPAN, last=True)
    if total is None:
        total = doc.labelled(LABELS["plain_total"], _AMOUNT_SPAN, last=True)
    invoice_total = amount(total.value) if total else None

    def charge(label: re.Pattern[str]) -> tuple[float, Found | None]:
        found = doc.labelled(label, _AMOUNT_SPAN, exclude=re.compile(r"\binclud|terms|%\s*$", re.I))
        return (amount(found.value) or 0.0, found) if found else (0.0, None)

    freight, freight_found = charge(LABELS["freight"])
    loading, loading_found = charge(LABELS["loading"])
    other_found = doc.labelled(LABELS["other_charge"], _AMOUNT_SPAN)
    other_name = None
    if other_found is not None and other_found.row is not None:
        name_match = LABELS["other_charge"].search(other_found.row.text)
        other_name = name_match.group(1).title() if name_match else None

    transporter = doc.labelled(LABELS["transporter"], exclude=re.compile(r"mode|vehicle", re.I))
    vehicle = doc.labelled(LABELS["vehicle"], _VEHICLE)
    awb = doc.labelled(
        LABELS["awb"], re.compile(r"([A-Z0-9][A-Z0-9/\-]{3,25})", re.I), exclude=re.compile(r"e\s*-?\s*way", re.I)
    )
    ewb = doc.labelled(LABELS["ewaybill"], _EWB)
    ewb_date = doc.labelled(LABELS["ewaybill_date"])

    lowered = text_all.lower()
    irn = _IRN.search(text_all.replace(" ", ""))
    is_e_invoice = bool(irn) or bool(re.search(r"\be-?\s?invoice\b|\birn\b|\back\.?\s*no\b", lowered))

    # -- flags, GST, signatory -------------------------------------------------------------
    copy_marks = re.search(r"\b(duplicate|triplicate|quadruplicate|extra\s+copy)\b", lowered)
    original = "original for recipient" in lowered or "original for buyer" in lowered
    gst_rates: dict[str, float] = {}
    for tax in ("cgst", "sgst", "igst"):
        for row in doc.rows:
            if re.search(rf"\b{tax}\b", row.text, re.I) and (m := _PERCENT.search(row.text)):
                gst_rates[tax] = float(m.group(1))
                break
    sgst_rate = gst_rates.get("sgst") or (
        gst_rates["cgst"] if "cgst" in gst_rates and re.search(r"\b(sgst|utgst)\b", lowered) else 0.0
    )

    signatory: Found | None = None
    for row in reversed(doc.rows):
        for cell in row.cells:
            if (m := LABELS["signatory"].match(cell.text)) and _COMPANY.search(m.group(1)):
                signatory = Found(m.group(1).strip(" :"), cell.confidence, row)
                break
        if signatory:
            break

    # -- e-way bill page ---------------------------------------------------------------------
    eway_page_rows = [row for row in doc.rows if row.page > 1 or re.search(r"e-?way\s*bill", lowered)]
    fs_eway: dict[str, Any] = {}
    eway_section = [row for row in doc.rows if re.search(r"\be\s*-?\s*way\s*bill\b", row.text, re.I)]
    if eway_section and any(
        re.search(r"generat|valid\s+(?:from|upto)|dispatch\s+from", r.text, re.I) for r in doc.rows
    ):
        start = eway_section[0].index
        section = doc.rows[start:]
        number_found = doc.labelled(LABELS["ewaybill"], _EWB, rows=section)
        gen = doc.labelled(LABELS["ewaybill_date"], rows=section)
        doc_no = doc.labelled(re.compile(r"\bdoc(?:ument)?\.?\s*no\b\.?", re.I), _DOC_NO, rows=section)
        from_g = doc.labelled(re.compile(r"\bfrom\b|\bgstin\s+of\s+supplier\b", re.I), _GSTIN_LOOSE, rows=section)
        to_g = doc.labelled(re.compile(r"\bto\b|\bgstin\s+of\s+recipient\b", re.I), _GSTIN_LOOSE, rows=section)
        dispatch = doc.labelled(re.compile(r"\bdispatch\s+from\b", re.I), _PINCODE, rows=section)
        delivery = doc.labelled(re.compile(r"\bship\s+to\b|\bdelivery\b", re.I), _PINCODE, rows=section)
        inv_amt = doc.labelled(
            re.compile(r"\btotal\s+inv(?:oice)?\.?\s*(?:amt|amount|value)\b", re.I), _AMOUNT_SPAN, rows=section
        )
        fs_eway = {
            "eway_bill_number": keep("eway.eway_bill_number", number_found) and number_found.value.replace(" ", ""),
            "eway_bill_date": parse_date(gen.value, reference) if gen else "",
            "document_number": keep("eway.document_number", doc_no) or "",
            "supplier_gstin": fix_gstin(from_g.value) if from_g else "",
            "recipient_gstin": fix_gstin(to_g.value) if to_g else "",
            "dispatch_pincode": keep("eway.dispatch_pincode", dispatch) or "",
            "delivery_pincode": keep("eway.delivery_pincode", delivery) or "",
            "total_invoice_amount": amount(inv_amt.value) if inv_amt else 0.0,
        }
    del eway_page_rows

    # -- line items ----------------------------------------------------------------------------
    items, item_conf = extract_items(doc)
    for index, row_conf in enumerate(item_conf):
        for name, value in row_conf.items():
            conf[f"line_items.{index}.{name}"] = round(value, 4)

    # -- blocks (the Gemini schema keys) ----------------------------------------------------------
    gstin_value = supplier_gstin[0] if supplier_gstin else ""
    if supplier_gstin:
        conf["gstin"] = conf["supplier.gstin"] = round(supplier_gstin[1].confidence, 4)
    invoice_block = {
        "extracted_gstin": gstin_value,
        "is_e_invoice": is_e_invoice,
        "invoice_number": keep("invoice.invoice_number", invoice_number) or "Not Found",
        "po_number": keep("po_number", po) or "",
        "invoice_total": invoice_total if invoice_total is not None else 0.0,
        "invoice_date": invoice_date or "",
        "additional_charges": {
            "freight_charge": freight,
            "loading_charge": loading,
            "other_charge": {"name": other_name or "", "amount": amount(other_found.value) if other_found else 0.0},
        },
        "transport_details": {
            "transporter_name": keep("invoice.transport_details.transporter_name", transporter) or "",
            "vehicle_number": (keep("invoice.transport_details.vehicle_number", vehicle) or "")
            .replace(" ", "")
            .replace("-", ""),
            "awb_number": keep("invoice.transport_details.awb_number", awb) or "",
        },
        "ewaybill_details": {
            "ewaybill_number": (keep("invoice.ewaybill_details.ewaybill_number", ewb) or "").replace(" ", ""),
            "ewaybill_date": parse_date(ewb_date.value, reference) if ewb_date else "",
        },
    }
    if total is not None:
        conf["invoice.invoice_total"] = round(total.confidence, 4)
    if date_found is not None:
        conf["invoice.invoice_date"] = round(date_found.confidence, 4)
    if freight_found:
        conf["invoice.additional_charges.freight_charge"] = round(freight_found.confidence, 4)
    if loading_found:
        conf["invoice.additional_charges.loading_charge"] = round(loading_found.confidence, 4)

    def party_out(
        prefix: str, out_name: str, party: dict[str, Found | None], name: Found | None = None
    ) -> dict[str, str]:
        name = name if name is not None else party.get("name")
        pan = pan_for(party)
        values = {
            f"{prefix}_name": name.value if name else "",
            f"{prefix}_gstin": party["gstin"].value if party.get("gstin") else "",
            f"{prefix}_pan": pan.value if pan else "",
            f"{prefix}_address": party["address"].value if party.get("address") else "",
        }
        for key, found in (
            ("name", name),
            ("gstin", party.get("gstin")),
            ("pan", pan),
            ("address", party.get("address")),
        ):
            if found is not None:
                conf[f"{out_name}.{key}"] = round(found.confidence, 4)
        return values

    supplier_party: dict[str, Found | None] = {
        "gstin": Found(supplier_gstin[0], supplier_gstin[1].confidence) if supplier_gstin else None,
        "pan": Found(
            supplier_pan,
            supplier_pan_found.confidence
            if supplier_pan_found
            else (supplier_gstin[1].confidence if supplier_gstin else 0.5),
        )
        if supplier_pan
        else None,
        "address": supplier_address,
    }
    fs_block = {
        "fs_supplier_info": party_out("supplier", "supplier", supplier_party, supplier_name),
        "fs_buyer_info": party_out("buyer", "buyer", buyer),
        "fs_consignee_info": party_out("consignee", "consignee", consignee),
        "fs_supplimentry_info": {
            "isOrignalInvocie": original,
            "isNotDuplicate": original or not copy_marks,
            "isTaxInvocie": "tax invoice" in lowered,
            "isOverwriting": bool(re.search(r"overwrit", lowered)),
            "isQRPresent": bool(irn),
        },
        "fs_signature_info": {
            "signatureSupplierName": signatory.value if signatory else "",
            "isSigned": False,
            "isStamped": False,
            "isStampedSigned": False,
        },
        "fs_gst_info": {
            "scgst_mentioend": bool(re.search(r"\b(cgst|sgst|utgst)\b", lowered)),
            "igst_mentioend": bool(re.search(r"\bigst\b", lowered)),
            "gst_details": {
                "cgst": {"rate": gst_rates.get("cgst", 0.0)},
                "sgst": {"rate": sgst_rate},
                "igst": {"rate": gst_rates.get("igst", 0.0)},
            },
        },
    }
    if fs_eway:
        fs_block["fs_eway_info"] = fs_eway
    if signatory is not None:
        conf["signature.signatory_name"] = round(signatory.confidence, 4)
    for path in ("signature.is_signed", "signature.is_stamped", "signature.is_signed_inside_stamp"):
        conf[path] = NOT_SEEN_CONFIDENCE

    items_block = {"ocr_item_count": len(items), "item_info": items}

    missing = []
    if invoice_number is None:
        missing.append("invoice_number")
    if invoice_total is None or invoice_total <= 0:
        missing.append("invoice_total")
    if not gstin_value:
        missing.append("supplier_gstin")
    if not items:
        missing.append("line_items")
    elif invoice_total:
        item_sum = sum(item.get("amount") or 0.0 for item in items)
        if item_sum > invoice_total * 1.02:  # rows read wrong: they add up to more than the invoice
            missing.append("line_items_consistent")
    return RulesResult({"invoice": invoice_block, "fs": fs_block, "items": items_block}, conf, missing)


# -- line items ---------------------------------------------------------------------------------

_TABLE_HEADER_HINT = re.compile(
    r"\b(?:description|particulars)\b.*\b(?:qty|quantity|amount|rate)\b|\bhsn\b.*\bqty\b", re.I
)


_TAX_COLUMNS = {"cgst_rate", "sgst_rate", "igst_rate", "gst_rate"}
# Columns the rules do not read. They still own their x-range, so their values
# (a tax amount, a batch number) do not spill into the neighbouring columns.
OTHER = "_other"


def _header_columns(row: Row) -> list[tuple[str, float, float]] | None:
    columns: list[tuple[str, float, float]] = []
    taken: set[str] = set()
    taxable_amount = False
    for cell in row.cells:
        for name, pattern in _ITEM_HEADERS:
            if not pattern.search(cell.text):
                continue
            if name in _TAX_COLUMNS and name in taken:
                # "CGST Amt" after "CGST Rate": a tax amount, not the line amount.
                columns.append((OTHER, cell.x0, cell.x1))
                break
            if name in taken and name != "amount":
                continue
            if name == "amount" and "amount" in taken:
                if taxable_amount:
                    # "Taxable Value" is the line amount; a later "Total Amount" includes tax.
                    columns.append((OTHER, cell.x0, cell.x1))
                    break
                # Otherwise the right-most amount column wins; the earlier one stays a column of its own.
                columns = [(OTHER, x0, x1) if c == "amount" else (c, x0, x1) for c, x0, x1 in columns]
            if name == "amount":
                taxable_amount = bool(re.search(r"taxable", cell.text, re.I))
            columns.append((name, cell.x0, cell.x1))
            taken.add(name)
            break
        else:
            if re.search(r"[A-Za-z]{2}", cell.text):
                columns.append((OTHER, cell.x0, cell.x1))
    names = {c[0] for c in columns}
    if "description" in names and len(names & {"quantity", "unit_price", "amount", "hsn_code"}) >= 2:
        return columns
    return None


def _is_header_part(row: Row) -> bool:
    """A line that can belong to a header: words, no figures (an item row has quantities and prices)."""
    return not any(re.search(r"\d{2}", c.text) for c in row.cells) and any(
        re.search(r"[A-Za-z]{2}", c.text) for c in row.cells
    )


def _stack_rows(rows: list[Row]) -> Row:
    """Header lines printed on top of each other ("Unit" over "Price"), read as one header row."""
    cells = sorted((c for row in rows for c in row.cells), key=lambda c: c.x0)
    stacks: list[list[OcrLine]] = []
    for cell in cells:
        for stack in stacks:
            left, right = min(c.x0 for c in stack), max(c.x1 for c in stack)
            overlap = min(cell.x1, right) - max(cell.x0, left)
            if overlap > 0.3 * min(cell.x1 - cell.x0, right - left):
                stack.append(cell)
                break
        else:
            stacks.append([cell])
    merged = []
    for stack in stacks:
        stack.sort(key=lambda c: c.y0)
        merged.append(
            OcrLine(
                " ".join(c.text for c in stack),
                min(c.confidence for c in stack),
                min(c.x0 for c in stack),
                min(c.y0 for c in stack),
                max(c.x1 for c in stack),
                max(c.y1 for c in stack),
                stack[0].page,
            )
        )
    return Row(merged, rows[0].page, rows[-1].index)


def _find_header(rows: list[Row], index: int) -> tuple[list[tuple[str, float, float]], int] | None:
    """
    The item table header starting at rows[index], if any, and the index of its last line.
    A header may wrap over up to three lines, with a group heading ("IGST") above some columns.
    """
    if not _is_header_part(rows[index]) and _header_columns(rows[index]) is None:
        return None
    best: tuple[int, int, list[tuple[str, float, float]]] | None = None  # (named columns, -lines, columns)
    for size in (1, 2, 3):
        window = rows[index : index + size]
        if len(window) < size or any(r.page != rows[index].page for r in window):
            break
        if size > 1:
            heights = [c.y1 - c.y0 for r in window for c in r.cells]
            line = sorted(heights)[len(heights) // 2] if heights else 0
            close = all(
                min(c.y0 for c in b.cells) - max(c.y1 for c in a.cells) < 1.2 * line
                for a, b in itertools.pairwise(window)
            )
            if not close or not all(_is_header_part(r) for r in window):
                break
        columns = _header_columns(window[0] if size == 1 else _stack_rows(window))
        if columns is None:
            continue
        named = sum(1 for c in columns if c[0] != OTHER)
        if best is None or named > best[0]:
            best = (named, -size, columns)
    if best is None:
        return None
    return best[2], index - best[1] - 1


def _split_spanning(cell: OcrLine, spread: list[tuple[str, float, float]]) -> list[tuple[str, OcrLine]]:
    """
    A cell OCR merged across columns ("PCS 8.40", "39172390 120"), split into its columns.
    Words are placed by their share of the cell's width; an HSN code glued to the quantity
    ("39172390120") is cut after its 8 digits.
    """
    spans = [(name, max(0.0, min(cell.x1, right) - max(cell.x0, left))) for name, left, right in spread]
    width = max(cell.x1 - cell.x0, 1.0)
    covered = [name for name, overlap in spans if overlap > 0.2 * width]
    if len(covered) < 2:
        return [(_column_of(cell, spread), cell)]
    if (
        "hsn_code" in covered
        and re.fullmatch(r"\d{9,14}", cell.text.replace(" ", ""))
        and covered.index("hsn_code") + 1 < len(covered)
    ):
        digits = cell.text.replace(" ", "")
        cut = cell.x0 + width * 8 / len(digits)
        nxt = covered[covered.index("hsn_code") + 1]
        return [
            ("hsn_code", OcrLine(digits[:8], cell.confidence, cell.x0, cell.y0, cut, cell.y1, cell.page)),
            (nxt, OcrLine(digits[8:], cell.confidence, cut, cell.y0, cell.x1, cell.y1, cell.page)),
        ]
    out: list[tuple[str, OcrLine]] = []
    position = 0
    for word in cell.text.split():
        start = cell.text.index(word, position)
        position = start + len(word)
        x0 = cell.x0 + width * start / len(cell.text)
        x1 = cell.x0 + width * position / len(cell.text)
        piece = OcrLine(word, cell.confidence, x0, cell.y0, x1, cell.y1, cell.page)
        name = _column_of(piece, spread)
        if out and out[-1][0] == name:
            last = out[-1][1]
            out[-1] = (name, OcrLine(f"{last.text} {word}", last.confidence, last.x0, last.y0, x1, last.y1, last.page))
        else:
            out.append((name, piece))
    return out


def _column_of(cell: OcrLine, columns: list[tuple[str, float, float]]) -> str:
    best, best_overlap = None, 0.0
    for name, x0, x1 in columns:
        overlap = min(cell.x1, x1) - max(cell.x0, x0)
        if overlap > best_overlap:
            best, best_overlap = name, overlap
    if best is not None:
        return best
    return min(columns, key=lambda c: abs((c[1] + c[2]) / 2 - cell.x_center))[0]


def _rate(cells: dict[str, list[OcrLine]], name: str) -> float | None:
    joined = " ".join(c.text for c in cells.get(name, []))
    m = _PERCENT.search(joined) or re.search(r"^\s*(\d{1,2}(?:\.\d{1,2})?)\s*$", joined)
    return float(m.group(1)) if m else None


def extract_items(doc: Doc) -> tuple[list[dict[str, Any]], list[dict[str, float]]]:
    items: list[dict[str, Any]] = []
    confs: list[dict[str, float]] = []
    index = 0
    rows = doc.rows
    igst_only = any(re.search(r"\bigst\b", r.text, re.I) for r in rows) and not any(
        re.search(r"\bcgst\b", r.text, re.I) for r in rows
    )
    while index < len(rows):
        found = _find_header(rows, index)
        if found is None:
            index += 1
            continue
        columns, index = found
        # Spread each column to the midpoint of its neighbours, so values that sit a little
        # left or right of their heading still land in it.
        columns.sort(key=lambda c: c[1])
        spread = []
        for i, (name, x0, x1) in enumerate(columns):
            left = (columns[i - 1][2] + x0) / 2 if i else x0 - 400
            right = (x1 + columns[i + 1][1]) / 2 if i + 1 < len(columns) else x1 + 400
            spread.append((name, left, right))
        page = rows[index].page
        index += 1
        current: dict[str, Any] | None = None
        current_conf: dict[str, float] = {}
        while index < len(rows) and rows[index].page == page:
            row = rows[index]
            if _TABLE_END.search(row.text) and not any(
                _column_of(c, spread) == "description"
                and re.search(r"[a-z]{4}", c.text, re.I)
                and not _TABLE_END.search(c.text)
                for c in row.cells
            ):
                break
            cells: dict[str, list[OcrLine]] = {}
            for cell in row.cells:
                for name, piece in _split_spanning(cell, spread):
                    cells.setdefault(name, []).append(piece)
            desc = " ".join(c.text for c in cells.get("description", [])).strip()
            glued = re.match(r"^(\d{1,3})[.)]?\s+(?=\S)", desc)
            expected = len(items) + (2 if current is not None else 1)
            if (
                glued
                and not cells.get("serial_no")
                and (any(c[0] == "serial_no" for c in spread) or int(glued.group(1)) == expected)
            ):
                cells["serial_no"] = [OcrLine(glued.group(1), 1.0, 0, 0, 0, 0)]
                desc = desc[glued.end() :]
            qty_text = " ".join(c.text for c in cells.get("quantity", []))
            qty = amount(qty_text)
            price = amount(" ".join(c.text for c in cells.get("unit_price", [])))
            value = amount(" ".join(c.text for c in cells.get("amount", [])))
            if desc and qty is not None and (price is not None or value is not None):
                if current is not None:
                    items.append(current)
                    confs.append(current_conf)
                unit_text = " ".join(c.text for c in cells.get("unit", []))
                unit_in_qty = re.search(r"[A-Za-z][A-Za-z.]{0,7}", qty_text)
                unit = (unit_text or (unit_in_qty.group(0) if unit_in_qty else "")).strip().upper() or None

                current = {
                    "serial_no": " ".join(c.text for c in cells.get("serial_no", [])).strip() or None,
                    "description": desc,
                    "quantity": qty,
                    "unit": unit,
                    "unit_price": price,
                    "amount": value,
                    "discount_percentage": amount(" ".join(c.text for c in cells.get("discount_percentage", []))),
                    "hsn_code": (re.search(r"\d{4,8}", " ".join(c.text for c in cells.get("hsn_code", []))) or [None])[
                        0
                    ],
                    "item_code": " ".join(c.text for c in cells.get("item_code", [])).strip() or None,
                    "vendor_article_code": None,
                    "cgst_rate": _rate(cells, "cgst_rate"),
                    "sgst_rate": _rate(cells, "sgst_rate"),
                    "igst_rate": _rate(cells, "igst_rate"),
                }
                gst = _rate(cells, "gst_rate")
                if gst is not None and current["igst_rate"] is None and current["cgst_rate"] is None:
                    if igst_only:
                        current["igst_rate"] = gst
                    else:
                        current["cgst_rate"] = current["sgst_rate"] = round(gst / 2, 2)
                current_conf = {
                    name: min(c.confidence for c in found)
                    for name, found in cells.items()
                    if found and name in current and current[name] is not None
                }
            elif desc and current is not None and not qty_text and not cells.get("amount"):
                current["description"] = f"{current['description']} {desc}".strip()  # a wrapped description line
            index += 1
        if current is not None:
            items.append(current)
            confs.append(current_conf)
    return items, confs
