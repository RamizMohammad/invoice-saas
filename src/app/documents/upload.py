"""
Upload validation.

Follows the base FileHandler rules (30 MB, PDF and common image types) with
one change: the type is sniffed from the file's bytes first and the filename
extension is ignored. Trusting the extension would let any file in as a
"PDF" by renaming it.

Document retention: the placeholder policy from phase 2, now applied.

RETENTION__DELETE_SOURCE_AFTER_DAYS=N removes the stored original of every
document older than N days, once a day (worker cron, 02:30 UTC). The
document record and its extraction results stay, so the result can still
be read; a re-extract answers source_missing. Unset (the default) keeps
files until they are deleted through the API. Whether to keep files at all is still a
product decision; this only enforces whichever number is chosen.

Document intake: upload, list, read and delete, for any document type.

Upload order: validate → dedup check → store the file → insert the record.
If the insert loses a race with an identical upload, the stored copy is
removed and the winner is returned, so a file is never extracted twice.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote

import filetype
import pymupdf
from fastapi import UploadFile

from src.app.core.db import Document, DuplicateError, utcnow
from src.app.core.storage import ObjectNotFoundError, StorageBackend, object_key
from src.app.documents.status import DocumentStatus
from src.app.documents.tables import DocumentRepository
from src.common.config import RetentionSettings, UploadSettings
from src.common.context import RequestContext
from src.common.errors import AppError, BadRequestError, NotFoundError, PayloadTooLargeError

# ---- upload validation ---------------------------------------------------------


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
    if content_type.startswith("image/") and content_type != "image/tiff":
        # Single-frame images: MuPDF can't open WebP, so check them with OpenCV,
        # which is also what the extraction service decodes images with.
        return _check_image(data)
    filetype_hint = "pdf" if content_type == "application/pdf" else content_type.split("/")[-1]
    try:
        with pymupdf.open(stream=data, filetype=filetype_hint) as document:
            if document.needs_pass:
                raise BadRequestError("Password-protected PDFs are not supported.")
            return max(document.page_count, 1)
    except AppError:
        raise
    except Exception as exc:
        logger.warning("Upload unreadable | type=%s | %s: %s", content_type, type(exc).__name__, exc)
        raise BadRequestError("The file is damaged or could not be read.") from exc


def _check_image(data: bytes) -> int:
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        logger.warning("Upload unreadable | image could not be decoded")
        raise BadRequestError("The file is damaged or could not be read.")
    return 1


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


# ---- retention -----------------------------------------------------------------


logger = logging.getLogger(__name__)

BATCH = 500


async def apply_retention(documents: DocumentRepository, storage: StorageBackend, settings: RetentionSettings) -> int:
    days = settings.delete_source_after_days
    if days is None:
        return 0
    cutoff = utcnow() - timedelta(days=days)
    removed = 0
    while True:
        batch = await documents.with_source_older_than(cutoff, BATCH)
        for document_id in batch:
            await storage.delete_prefix(document_prefix(document_id))
            await documents.mark_source_deleted(document_id)
            removed += 1
        if len(batch) < BATCH:
            break
    logger.info("Retention applied | older_than_days=%d | sources_removed=%d", days, removed)
    return removed


# ---- document ------------------------------------------------------------------


logger = logging.getLogger(__name__)

_CHUNK = 1024 * 1024
_MAX_FILENAME = 255

# Called with the document id after a document is deleted, e.g. to remove its extraction results.
DeleteHook = Callable[[str], Awaitable[None]]


def document_prefix(document_id: str) -> str:
    return object_key("documents", document_id) + "/"


class DocumentService:
    def __init__(
        self,
        *,
        repository: DocumentRepository,
        storage: StorageBackend,
        upload_settings: UploadSettings,
        delete_hooks: Sequence[DeleteHook] = (),
    ) -> None:
        self._documents = repository
        self._storage = storage
        self._upload = upload_settings
        self._delete_hooks = list(delete_hooks)

    async def upload(
        self, doc_type: str, data: bytes, filename: str | None, *, dedupe: bool = True
    ) -> tuple[Document, bool]:
        """
        Store a new document. Returns (document, is_duplicate).

        With dedupe=False the file is always stored as a new document and is
        never returned for a later identical upload. A caller that keeps its
        own owners (the accounts app) uses this so two owners never share one.
        """
        from src.extraction.doc_types import get_document_type

        RequestContext.set_function_type(f"{doc_type.upper()}-UPLOAD")
        validated = await validate_upload(data, self._upload, get_document_type(doc_type).mime_types)

        existing = await self._documents.find_by_hash(doc_type, validated.sha256) if dedupe else None
        if existing is not None:
            logger.info("Duplicate upload, returning existing | document=%s", existing["id"])
            return existing, True

        document_id = self._documents.new_document_id()
        storage_key = object_key("documents", document_id, f"original.{validated.extension}")
        await self._storage.put(storage_key, data, content_type=validated.content_type)

        try:
            record = await self._documents.create(
                {
                    "id": document_id,
                    "doc_type": doc_type,
                    "filename": _clean_filename(filename),
                    "content_type": validated.content_type,
                    "size_bytes": validated.size_bytes,
                    "page_count": validated.page_count,
                    "sha256": validated.sha256,
                    "storage_key": storage_key,
                    "deduplicated": dedupe,
                },
            )
        except DuplicateError:
            await self._storage.delete(storage_key)
            winner = await self._documents.find_by_hash(doc_type, validated.sha256)
            if winner is None:  # the winner was deleted in between; extremely unlikely
                raise
            return winner, True

        logger.info(
            "Document uploaded | document=%s | mime=%s | size=%dB | pages=%d",
            document_id,
            validated.content_type,
            validated.size_bytes,
            validated.page_count,
        )
        return record, False

    async def get(self, document_id: str) -> Document:
        record = await self._documents.get(document_id)
        if record is None:
            raise NotFoundError("Extraction not found.")
        return record

    async def original(self, document: Document) -> tuple[bytes, str, str]:
        """The uploaded file as stored: (bytes, content type, filename)."""
        try:
            data = await self._storage.get(document["storage_key"])
        except ObjectNotFoundError as exc:
            raise NotFoundError("The uploaded file is no longer available.") from exc
        return data, document["content_type"], document["filename"]

    async def list(
        self,
        *,
        limit: int,
        doc_type: str | None,
        cursor: str | None,
        status: list[DocumentStatus] | None,
        ids: list[str] | None = None,
    ) -> tuple[list[Document], str | None]:
        if cursor is not None and not cursor.startswith("doc_"):
            raise BadRequestError("Invalid cursor.")
        records = await self._documents.list(
            limit=limit + 1, doc_type=doc_type, before_id=cursor, statuses=status, ids=ids
        )
        page, more = records[:limit], len(records) > limit
        return page, (page[-1]["id"] if more else None)

    async def delete(self, document_id: str) -> None:
        RequestContext.set_function_type("DOCUMENT-DELETE")
        record = await self._documents.soft_delete(document_id)
        if record is None:
            raise NotFoundError("Extraction not found.")

        removed = await self._storage.delete_prefix(document_prefix(document_id))
        for hook in self._delete_hooks:
            await hook(document_id)
        logger.info("Document deleted | document=%s | objects_removed=%d", document_id, removed)

    async def read_capped(self, file: UploadFile) -> bytes:
        """Read the upload without ever holding more than the size limit + one chunk."""
        limit = self._upload.max_file_size_bytes
        chunks: list[bytes] = []
        total = 0
        while chunk := await file.read(_CHUNK):
            total += len(chunk)
            if total > limit:
                raise PayloadTooLargeError(f"File size exceeds the {self._upload.max_file_size_mb} MB limit.")
            chunks.append(chunk)
        return b"".join(chunks)


def file_headers(filename: str) -> dict[str, str]:
    """Headers for serving an uploaded file inline: never sniffed as another type."""
    ascii_name = "".join(ch if ch.isascii() and ch not in '"\\' else "_" for ch in filename) or "document"
    return {
        "Content-Disposition": f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=300",
    }


def _clean_filename(name: str | None) -> str:
    """Keep the display name only: no directories, no control characters."""
    base = (name or "document").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(ch for ch in base if ch.isprintable()).strip()
    return (cleaned or "document")[:_MAX_FILENAME]
