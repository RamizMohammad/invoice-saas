"""
Matching line items to the customer's product list (optional).

When an upload carries `products` (a PO or catalogue, see the README), every
line item is matched to at most one product, in this order:

  1. SpoItemID   a standalone 6-7 digit token in the row equals a product_id
  2. MSN         an "MSN..." token in the row equals a product's msn_no
  3. Description the closest product name/description (token and sequence
                 similarity), above MIN_SIMILARITY

One product is used for one row only. Matches by id or MSN are final; the
rest are assigned best-score first. Rows and products that find no partner
are left unmatched. Runs after extraction, so it works the same whichever
engine read the invoice.
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from typing import Any

from src.extraction.models.invoice import LineItem, MatchedLineItem

MIN_SIMILARITY = 0.55
MAX_PRODUCTS = 2000
_FIELDS = (
    "product_id",
    "product_name",
    "product_description",
    "msn_no",
    "qty",
    "unit_price",
    "unit",
    "hsn_code",
    "vendor_article_code",
)
_ID_TOKEN = re.compile(r"(?<![0-9A-Za-z])(\d{6,7})(?![0-9A-Za-z])")
_MSN_TOKEN = re.compile(r"(?<![0-9A-Za-z])(MSN[A-Z0-9]+)(?![0-9A-Za-z])", re.IGNORECASE)
_WORD = re.compile(r"[a-z0-9]+")


def _row_text(item: LineItem) -> str:
    return " ".join(str(v) for v in (item.description, item.item_code, item.vendor_article_code) if v)


def _words(value: str | None) -> set[str]:
    return set(_WORD.findall((value or "").lower()))


def similarity(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return 0.0
    overlap = len(wa & wb) / min(len(wa), len(wb))
    sequence = SequenceMatcher(None, " ".join(sorted(wa)), " ".join(sorted(wb))).ratio()
    return round(0.6 * overlap + 0.4 * sequence, 4)


def _num(value: Any) -> float | None:
    try:
        return None if value in (None, "") else float(str(value).replace(",", ""))
    except ValueError:
        return None


def _matched(item: LineItem, product: dict[str, Any], how: str) -> MatchedLineItem:
    db_qty = _num(product.get("qty", product.get("quantity")))
    db_price = _num(product.get("unit_price"))
    db_unit = (str(product.get("unit") or "").upper() or None) if product.get("unit") else None
    db_hsn = str(product["hsn_code"]) if product.get("hsn_code") not in (None, "") else None
    remarks = []
    qty_ok = db_qty is not None and item.quantity is not None and abs(db_qty - item.quantity) < 1e-6
    if db_qty is not None and item.quantity is not None and not qty_ok:
        remarks.append(f"quantity {item.quantity:g} on the invoice, {db_qty:g} in the list")
    if db_price is not None and item.unit_price is not None and abs(db_price - item.unit_price) > 0.005:
        remarks.append(f"unit price {item.unit_price:g} on the invoice, {db_price:g} in the list")
    if db_unit and item.unit and db_unit != item.unit:
        remarks.append(f"unit {item.unit} on the invoice, {db_unit} in the list")
    if db_hsn and item.hsn_code and db_hsn != item.hsn_code:
        remarks.append(f"HSN {item.hsn_code} on the invoice, {db_hsn} in the list")
    return MatchedLineItem(
        **item.model_dump(),
        product_id=str(product.get("product_id")),
        db_product_name=product.get("product_name"),
        db_quantity=db_qty,
        db_unit_price=db_price,
        db_unit=db_unit,
        db_hsn_code=db_hsn,
        identified_through=how,
        match_status=qty_ok,
        match_remark="; ".join(remarks) or None,
    )


def match_products(
    items: list[LineItem], products: list[dict[str, Any]]
) -> tuple[list[LineItem | MatchedLineItem], dict[str, Any]]:
    products = [p for p in products if isinstance(p, dict) and p.get("product_id") not in (None, "")]
    by_id = {str(p["product_id"]): p for p in products}
    by_msn = {str(p["msn_no"]).upper(): p for p in products if p.get("msn_no")}
    used: set[str] = set()
    assigned: dict[int, tuple[dict[str, Any], str]] = {}

    for index, item in enumerate(items):  # 1 and 2: exact tokens
        text = _row_text(item)
        for token in _ID_TOKEN.findall(text):
            if token in by_id and token not in used:
                assigned[index] = (by_id[token], "SpoItemID")
                used.add(token)
                break
        if index in assigned:
            continue
        for token in _MSN_TOKEN.findall(text):
            product = by_msn.get(token.upper())
            if product and str(product["product_id"]) not in used:
                assigned[index] = (product, "MSN")
                used.add(str(product["product_id"]))
                break

    candidates = []  # 3: description similarity, best first
    for index, item in enumerate(items):
        if index in assigned:
            continue
        for product in products:
            if str(product["product_id"]) in used:
                continue
            score = max(
                similarity(item.description, product.get("product_name")),
                similarity(item.description, product.get("product_description")),
            )
            if score >= MIN_SIMILARITY:
                candidates.append((score, index, str(product["product_id"])))
    for _, index, product_id in sorted(candidates, reverse=True):
        if index in assigned or product_id in used:
            continue
        assigned[index] = (by_id[product_id], "Description")
        used.add(product_id)

    out: list[LineItem | MatchedLineItem] = []
    for index, item in enumerate(items):
        if index in assigned:
            product, how = assigned[index]
            out.append(_matched(item, product, how))
        else:
            out.append(MatchedLineItem(**item.model_dump(), match_remark="No matching product in the list"))
    matched = [row for row in out if isinstance(row, MatchedLineItem) and row.product_id]
    summary = {
        "products_provided": len(products),
        "items_matched": len(matched),
        "items_matched_by_quantity": f"{sum(1 for row in matched if row.match_status)}/{len(items)}",
        "unmatched_product_ids": [pid for pid in by_id if pid not in used],
    }
    return out, summary


def parse_products(raw: str) -> list[dict[str, Any]]:
    """The `products` form field: a JSON array of objects, each with a product_id. Raises BadRequestError."""
    from src.common.errors import BadRequestError

    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise BadRequestError("products must be a JSON array.") from exc
    if not isinstance(data, list) or not all(isinstance(p, dict) for p in data):
        raise BadRequestError("products must be a JSON array of objects.")
    if len(data) > MAX_PRODUCTS:
        raise BadRequestError(f"products can list at most {MAX_PRODUCTS} lines.")
    cleaned = []
    for index, product in enumerate(data):
        if product.get("product_id") in (None, ""):
            raise BadRequestError(f"products[{index}] needs a product_id.")
        cleaned.append({key: product[key] for key in _FIELDS if key in product})
    return cleaned
