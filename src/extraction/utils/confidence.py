"""
Field confidence for an invoice extraction.

The in-house model reports a confidence per field; Gemini does not. Scores:

  value missing (null / "")               0.0
  taken from the e-invoice QR             0.99   (signed by the IRP)
  engine-reported score                   as reported
  otherwise                               EXTRACTION__DEFAULT_CONFIDENCE (0.85)

then capped by local checks that catch common misreads:
  GSTIN failing format or checksum        <= 0.40
  GSTIN whose check character we repaired <= 0.75
  PAN failing format                      <= 0.40
  invoice_date not YYYY-MM-DD             <= 0.30

The scores are a ranking aid for review ("look at the red ones first"), not
a calibrated probability, and are documented as such in the README.
"""

from __future__ import annotations

import re
from typing import Any

from src.extraction.models.outcome import FieldSource, FieldValue
from src.extraction.utils.gstin import is_valid_gstin

_PAN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
QR_CONFIDENCE = 0.99


def score(path: str, value: Any, source: FieldSource, reported: float | None, default: float) -> float:
    if value is None or value == "":
        return 0.0
    if source is FieldSource.QR:
        return QR_CONFIDENCE
    if source is FieldSource.DERIVED:
        return 1.0

    confidence = reported if reported is not None else default
    leaf = path.rsplit(".", 1)[-1]
    if leaf == "gstin" and isinstance(value, str):
        if not is_valid_gstin(value):
            confidence = min(confidence, 0.40)
        elif source is FieldSource.CHECKSUM:
            confidence = min(confidence, 0.75)
    elif leaf == "pan" and isinstance(value, str) and not _PAN.match(value):
        confidence = min(confidence, 0.40)
    elif path == "invoice.invoice_date" and not _ISO_DATE.match(str(value)):
        confidence = min(confidence, 0.30)
    return round(confidence, 4)


def flatten(
    result: dict[str, Any],
    *,
    sources: dict[str, FieldSource],
    reported: dict[str, float],
    default: float,
    caps: dict[str, float] | None = None,
) -> tuple[dict[str, FieldValue], list[dict[str, FieldValue]]]:
    """
    Nested result -> {"invoice.invoice_number": FieldValue, ...} plus one map per line item.
    `caps` lowers the confidence of given paths (fields a failed cross-check doubts).
    """
    fields: dict[str, FieldValue] = {}
    caps = caps or {}

    def capped(path: str, confidence: float) -> float:
        return min(confidence, caps[path]) if path in caps and confidence > 0 else confidence

    def walk(node: Any, prefix: str) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                walk(child, f"{prefix}.{key}" if prefix else key)
            return
        source = sources.get(prefix, FieldSource.MODEL)
        confidence = capped(prefix, score(prefix, node, source, reported.get(prefix), default))
        fields[prefix] = FieldValue(value=node, confidence=confidence, source=source)

    for key, value in result.items():
        if key == "line_items":
            continue
        if value is None:
            continue  # a whole section that could not be extracted (e.g. FS soft fail)
        walk(value, key)

    line_items: list[dict[str, FieldValue]] = []
    for index, item in enumerate(result.get("line_items") or []):
        row: dict[str, FieldValue] = {}
        for name, value in item.items():
            path = f"line_items.{index}.{name}"
            row[name] = FieldValue(
                value=value,
                confidence=capped(path, score(path, value, FieldSource.MODEL, reported.get(path), default)),
                source=FieldSource.MODEL,
            )
        line_items.append(row)
    return fields, line_items
