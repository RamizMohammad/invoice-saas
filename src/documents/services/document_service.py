"""
Document intake: upload, list, read and delete, for any document type.

Upload order: validate → dedup check → store the file → insert the record.
If the insert loses a race with an identical upload, the stored copy is
removed and the winner is returned, so a file is never extracted twice.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence

from fastapi import UploadFile

from src.common.config.settings import UploadSettings
from src.common.context.request_context import RequestContext
from src.common.db.repository import Document, DuplicateError
from src.common.errors.exceptions import BadRequestError, NotFoundError, PayloadTooLargeError
from src.common.storage.base import StorageBackend, object_key
from src.documents.models.document import DocumentStatus
from src.documents.repositories.document_repository import DocumentRepository
from src.documents.services.upload_validation import validate_upload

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


def _clean_filename(name: str | None) -> str:
    """Keep the display name only: no directories, no control characters."""
    base = (name or "document").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(ch for ch in base if ch.isprintable()).strip()
    return (cleaned or "document")[:_MAX_FILENAME]
