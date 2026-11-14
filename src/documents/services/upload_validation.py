"""
Upload validation.

Follows the base FileHandler rules (30 MB, PDF and common image types) with
one change: the type is sniffed from the file's bytes first and the filename
extension is ignored. Trusting the extension would let any file in as a
"PDF" by renaming it.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
from collections.abc import Sequence
from dataclasses import dataclass

import filetype
import pymupdf

from src.common.config.settings import UploadSettings
from src.common.errors.exceptions import AppError, BadRequestError, PayloadTooLargeError

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = "text/csv"

_EXTENSIONS = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/bmp": "bmp",
    "image/tiff": "tiff",
    XLSX: "xlsx",
    CSV: "csv",
}
_LABELS = {
    "application/pdf": "PDF",
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/gif": "GIF",
    "image/webp": "WebP",
    "image/bmp": "BMP",
    "image/tiff": "TIFF",
    XLSX: "Excel (.xlsx)",
    CSV: "CSV",
}


class UnsupportedFileError(AppError):
    status_code, code, message = 415, "unsupported_file_type", "This file type is not supported."


@dataclass(frozen=True)
class ValidatedFile:
    content_type: str
    extension: str
    size_bytes: int
    page_count: int
    sha256: str


def sniff(data: bytes) -> str:
    """The file's type from its bytes. Spreadsheets need the whole zip; CSV has no magic number."""
    kind = filetype.guess(data[:261])
    if kind is not None and kind.mime == "application/zip":
        kind = filetype.guess(data)
    if kind is not None:
        return kind.mime
    return CSV if _looks_like_csv(data) else "application/octet-stream"


def _looks_like_csv(data: bytes) -> bool:
    head = data[:65536]
    if b"\x00" in head:
        return False
    try:
        text = head.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = head.decode("cp1252")
        except UnicodeDecodeError:
            return False
    first = text.splitlines()[0] if text.splitlines() else ""
    return any(sep in first for sep in (",", ";", "\t", "|"))


async def validate_upload(data: bytes, settings: UploadSettings, allowed: Sequence[str] | None = None) -> ValidatedFile:
    """`allowed` is the document type's formats; the upload settings' list when not given."""
    if not data:
        raise BadRequestError("The uploaded file is empty.")
    if len(data) > settings.max_file_size_bytes:
        raise PayloadTooLargeError(f"File size exceeds the {settings.max_file_size_mb} MB limit.")

    allowed = list(allowed or settings.allowed_mime_types)
    content_type = sniff(data)
    if content_type not in allowed:
        names = ", ".join(_LABELS.get(mime, mime) for mime in allowed)
        raise UnsupportedFileError(
            f"File type not supported. Allowed types: {names}.", details={"detected_type": content_type}
        )

    page_count = await asyncio.to_thread(_count_pages, data, content_type)
    if page_count > settings.max_pages:
        raise PayloadTooLargeError(f"Document has {page_count} pages; the limit is {settings.max_pages}.")

    return ValidatedFile(
        content_type=content_type,
        extension=_EXTENSIONS.get(content_type, "bin"),
        size_bytes=len(data),
        page_count=page_count,
        sha256=hashlib.sha256(data).hexdigest(),
    )


def _count_pages(data: bytes, content_type: str) -> int:
    if content_type == CSV:
        return 1
    if content_type == XLSX:
        return _count_sheets(data)
    filetype_hint = "pdf" if content_type == "application/pdf" else content_type.split("/")[-1]
    try:
        with pymupdf.open(stream=data, filetype=filetype_hint) as document:
            if document.needs_pass:
                raise BadRequestError("Password-protected PDFs are not supported.")
            return max(document.page_count, 1)
    except AppError:
        raise
    except Exception as exc:
        raise BadRequestError("The file is damaged or could not be read.") from exc


def _count_sheets(data: bytes) -> int:
    """A workbook's "pages" are its non-empty sheets."""
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise BadRequestError("The spreadsheet is damaged or could not be read.") from exc
    try:
        return max(1, sum(1 for sheet in workbook.worksheets if (sheet.max_row or 0) > 0))
    finally:
        workbook.close()
