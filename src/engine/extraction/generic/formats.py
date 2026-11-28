"""
The format layer: turns an uploaded file into what an engine can read.

    PDF, images      passed through as they are
    Excel (.xlsx)    every non-empty sheet as tab-separated text, one "## Sheet" heading each
    CSV              decoded to UTF-8 text

Spreadsheets reach the model as text/plain. Cells are read as their
values (data_only), so a formula shows its last computed result.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime

from src.engine.documents.services.upload_validation import CSV, XLSX

# Enough for a year of daily transactions; beyond this the text is cut and a warning raised.
MAX_ROWS = 20_000
TEXT_MIME = "text/plain"


class FormatConversion:
    def __init__(self, data: bytes, mime_type: str, truncated: bool = False) -> None:
        self.data = data
        self.mime_type = mime_type
        self.truncated = truncated


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d") if value.time() == datetime.min.time() else value.isoformat(" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).replace("\t", " ").replace("\n", " ").strip()


def xlsx_to_text(data: bytes) -> tuple[str, bool]:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out: list[str] = []
    rows_written = 0
    truncated = False
    try:
        for sheet in workbook.worksheets:
            lines = []
            for row in sheet.iter_rows(values_only=True):
                cells = [_cell(v) for v in row]
                while cells and not cells[-1]:
                    cells.pop()
                if not cells:
                    continue
                if rows_written >= MAX_ROWS:
                    truncated = True
                    break
                lines.append("\t".join(cells))
                rows_written += 1
            if lines:
                out.append(f"## Sheet: {sheet.title}\n" + "\n".join(lines))
            if truncated:
                break
    finally:
        workbook.close()
    return "\n\n".join(out), truncated


def csv_to_text(data: bytes) -> tuple[str, bool]:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("utf-8", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
        rows = list(csv.reader(io.StringIO(text), dialect))
    except csv.Error:
        rows = list(csv.reader(io.StringIO(text)))
    truncated = len(rows) > MAX_ROWS
    lines = ["\t".join(cell.strip() for cell in row) for row in rows[:MAX_ROWS] if any(c.strip() for c in row)]
    return "\n".join(lines), truncated


def to_engine_input(data: bytes, mime_type: str) -> FormatConversion:
    if mime_type == XLSX:
        text, truncated = xlsx_to_text(data)
        return FormatConversion(text.encode("utf-8"), TEXT_MIME, truncated)
    if mime_type == CSV:
        text, truncated = csv_to_text(data)
        return FormatConversion(text.encode("utf-8"), TEXT_MIME, truncated)
    return FormatConversion(data, mime_type)
