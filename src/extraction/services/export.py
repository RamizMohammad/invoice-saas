"""
Export of an extraction as JSON, CSV or XLSX (GET /{id}/export?format=...).

Columns come from the template used for the extraction: its field lists and
order, its labels as headings, and its review threshold for flagging fields.
Without a template every field is exported in schema order.

  json  values by field path, confidence by field path, line items, and the
        list of paths below the review threshold
  csv   one row per line item with the header fields repeated (the shape most
        ERP imports take); one row when there are no line items
  xlsx  sheet "Fields" (field, value, confidence, source) and sheet
        "Line items"; values below the review threshold are highlighted

Text that a spreadsheet would run as a formula (=, +, -, @ first) is
prefixed with an apostrophe in CSV and XLSX.
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime
from enum import StrEnum
from typing import Any

from src.extraction.registry import ResultSchema
from src.templates.models.template_models import TemplateSettings


class ExportFormat(StrEnum):
    JSON = "json"
    CSV = "csv"
    XLSX = "xlsx"


MEDIA_TYPES = {
    ExportFormat.JSON: "application/json",
    ExportFormat.CSV: "text/csv; charset=utf-8",
    ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def _cell(value: Any) -> Any:
    """Spreadsheet-friendly value: lists and dicts as JSON text, None as empty."""
    if value is None:
        return ""
    if isinstance(value, list | dict):
        return json.dumps(value, ensure_ascii=False)
    return _safe(value)


def export_filename(original: str, fmt: ExportFormat) -> str:
    stem = original.rsplit(".", 1)[0] if "." in original else original
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "document"
    return f"{stem[:80]}-extraction.{fmt.value}"


class Exporter:
    def __init__(
        self, document: dict[str, Any], record: dict[str, Any], template: TemplateSettings, schema: ResultSchema
    ):
        self._document = document
        self._record = record
        self._template = template
        self._fields: dict[str, dict[str, Any]] = record.get("fields") or {}
        self._items: list[dict[str, dict[str, Any]]] = record.get("line_items") or []
        self.header_paths = template.fields or schema.field_paths()
        self.item_names = template.line_item_fields or schema.line_item_fields()

    def label(self, path: str) -> str:
        return self._template.labels.get(path) or path

    def item_label(self, name: str) -> str:
        return self._template.labels.get(f"line_items.{name}") or f"line_items.{name}"

    def _field(self, path: str) -> dict[str, Any]:
        return self._fields.get(path) or {"value": None, "confidence": 0.0, "source": None}

    def _needs_review(self, cell: dict[str, Any]) -> bool:
        return cell.get("value") not in (None, "") and cell.get("confidence", 0.0) < self._template.review_threshold

    def render(self, fmt: ExportFormat) -> bytes:
        return {ExportFormat.JSON: self.json, ExportFormat.CSV: self.csv, ExportFormat.XLSX: self.xlsx}[fmt]()

    # -- json -----------------------------------------------------------------

    def json(self) -> bytes:
        fields = {path: self._field(path) for path in self.header_paths}
        items = [{name: (row.get(name) or {}).get("value") for name in self.item_names} for row in self._items]
        review = [path for path, cell in fields.items() if self._needs_review(cell)]
        review += [
            f"line_items.{i}.{name}"
            for i, row in enumerate(self._items)
            for name in self.item_names
            if self._needs_review(row.get(name) or {})
        ]
        finished = self._record.get("finished_at")
        payload = {
            "document": {
                "id": self._document["_id"],
                "filename": self._document["filename"],
                "doc_type": self._document["doc_type"],
                "status": self._document["status"],
            },
            "extraction": {
                "id": self._record["_id"],
                "status": self._record["status"],
                "engine": self._record.get("engine"),
                "model_version": self._record.get("model_version"),
                "extracted_at": finished.isoformat() if isinstance(finished, datetime) else finished,
                "revision": self._record.get("revision") or 0,
            },
            "fields": {path: cell["value"] for path, cell in fields.items()},
            "confidence": {path: cell["confidence"] for path, cell in fields.items()},
            "line_items": items,
            "needs_review": review,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    # -- csv ------------------------------------------------------------------

    def csv(self) -> bytes:
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([self.label(p) for p in self.header_paths] + [self.item_label(n) for n in self.item_names])
        header_values = [_cell(self._field(path)["value"]) for path in self.header_paths]
        rows = self._items or [{}]
        for row in rows:
            writer.writerow(header_values + [_cell((row.get(name) or {}).get("value")) for name in self.item_names])
        # BOM so Excel opens UTF-8 (rupee signs, Indian names) correctly.
        return ("﻿" + buffer.getvalue()).encode("utf-8")

    # -- xlsx -----------------------------------------------------------------

    def xlsx(self) -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        review_fill = PatternFill("solid", start_color="FFF4CE", end_color="FFF4CE")
        bold = Font(bold=True)

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Fields"
        sheet.append(["Field", "Label", "Value", "Confidence", "Source"])
        for path in self.header_paths:
            cell = self._field(path)
            sheet.append([path, self.label(path), _cell(cell["value"]), cell["confidence"], cell.get("source") or ""])
            if self._needs_review(cell):
                for column in range(1, 6):
                    sheet.cell(row=sheet.max_row, column=column).fill = review_fill
        for column, width in zip("ABCDE", (42, 32, 48, 12, 10), strict=True):
            sheet.column_dimensions[column].width = width

        items = workbook.create_sheet("Line items")
        items.append(["#"] + [self.item_label(name) for name in self.item_names])
        for index, row in enumerate(self._items, start=1):
            items.append([index] + [_cell((row.get(name) or {}).get("value")) for name in self.item_names])
            for offset, name in enumerate(self.item_names, start=2):
                if self._needs_review(row.get(name) or {}):
                    items.cell(row=items.max_row, column=offset).fill = review_fill

        for ws in (sheet, items):
            ws.freeze_panes = "A2"
            for header in ws[1]:
                header.font = bold

        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()
