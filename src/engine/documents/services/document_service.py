"""
Document intake: upload, list, read and delete, for any document type.

Upload order: validate → dedup check → store the file → insert the record.
If the insert loses a race with an identical upload, the stored copy is
removed and the winner is returned, so a file is never billed twice.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime

from fastapi import UploadFile
from pymongo.errors import DuplicateKeyError

from src.common.auth.principal import Principal
from src.common.config.settings import UploadSettings
from src.common.context.request_context import RequestContext
from src.common.db.repository import Document
from src.common.errors.exceptions import BadRequestError, NotFoundError, PayloadTooLargeError
from src.common.storage.base import StorageBackend, object_key
from src.engine.documents.models.document import DocumentSource, DocumentStatus
from src.engine.documents.repositories.document_repository import DocumentRepository
from src.engine.documents.services.upload_validation import validate_upload

logger = logging.getLogger(__name__)

_CHUNK = 1024 * 1024
_MAX_FILENAME = 255

# Called after a document is deleted, e.g. to remove its extraction results.
DeleteHook = Callable[[str, str], Awaitable[None]]


def document_prefix(tenant_id: str, document_id: str) -> str:
    return object_key(tenant_id, "documents", document_id) + "/"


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
        self, principal: Principal, doc_type: str, file: UploadFile, *, source: DocumentSource
    ) -> tuple[Document, bool]:
        """Store a new document. Returns (document, is_duplicate)."""
        RequestContext.set_function_type(f"{doc_type.upper()}-UPLOAD")
        data = await self.read_capped(file)
        return await self.upload_bytes(principal, doc_type, data, file.filename, source=source)

    async def upload_bytes(
        self, principal: Principal, doc_type: str, data: bytes, filename: str | None, *, source: DocumentSource
    ) -> tuple[Document, bool]:
        from src.engine.extraction.registry import get_document_type

        try:
            mime_types = get_document_type(doc_type).mime_types
        except LookupError:
            mime_types = None
        validated = await validate_upload(data, self._upload, mime_types)

        existing = await self._documents.find_by_hash(principal.tenant_id, doc_type, validated.sha256)
        if existing is not None:
            logger.info("Duplicate upload, returning existing | document=%s", existing["_id"])
            return existing, True

        document_id = self._documents.new_document_id()
        storage_key = object_key(principal.tenant_id, "documents", document_id, f"original.{validated.extension}")
        await self._storage.put(storage_key, data, content_type=validated.content_type)

        try:
            record = await self._documents.create(
                principal.tenant_id,
                {
                    "_id": document_id,
                    "doc_type": doc_type,
                    "filename": _clean_filename(filename),
                    "content_type": validated.content_type,
                    "size_bytes": validated.size_bytes,
                    "page_count": validated.page_count,
                    "sha256": validated.sha256,
                    "storage_key": storage_key,
                    "source": source,
                    "uploaded_by": principal.user_id or principal.api_key_id,
                },
            )
        except DuplicateKeyError:
            await self._storage.delete(storage_key)
            winner = await self._documents.find_by_hash(principal.tenant_id, doc_type, validated.sha256)
            if winner is None:  # the winner was deleted in between; extremely unlikely
                raise
            return winner, True

        logger.info(
            "Document uploaded | document=%s | mime=%s | size=%dB | pages=%d | source=%s",
            document_id,
            validated.content_type,
            validated.size_bytes,
            validated.page_count,
            source,
        )
        return record, False

    async def get(self, principal: Principal, doc_type: str, document_id: str) -> Document:
        record = await self._documents.get(principal.tenant_id, doc_type, document_id)
        if record is None:
            raise NotFoundError(f"{doc_type.replace('_', ' ').capitalize()} not found.")
        return record

    async def list(
        self,
        principal: Principal,
        doc_type: str,
        *,
        limit: int,
        cursor: str | None,
        status: DocumentStatus | None,
        created_from: datetime | None,
        created_to: datetime | None,
    ) -> tuple[list[Document], str | None]:
        if cursor is not None and not cursor.startswith("doc_"):
            raise BadRequestError("Invalid cursor.")
        records = await self._documents.list(
            principal.tenant_id,
            doc_type,
            limit=limit + 1,
            before_id=cursor,
            status=status,
            created_from=created_from,
            created_to=created_to,
        )
        page, more = records[:limit], len(records) > limit
        return page, (page[-1]["_id"] if more else None)

    async def delete(self, principal: Principal, doc_type: str, document_id: str) -> None:
        RequestContext.set_function_type(f"{doc_type.upper()}-DELETE")
        record = await self._documents.soft_delete(principal.tenant_id, doc_type, document_id)
        if record is None:
            raise NotFoundError(f"{doc_type.replace('_', ' ').capitalize()} not found.")

        removed = await self._storage.delete_prefix(document_prefix(principal.tenant_id, document_id))
        for hook in self._delete_hooks:
            await hook(principal.tenant_id, document_id)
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
