"""
Extraction records: one per extraction run of a document, with the engine,
attempts, status, the nested result, the flat fields with confidence, usage
(pages, tokens, cost) and, internally, the error detail. A re-extract adds a
record; the document points at its latest successful one. Deleted with the
document.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    cast,
    delete,
    insert,
    literal,
    select,
    text,
    update,
)
from sqlalchemy import update as sql_update
from sqlalchemy.dialects.postgresql import JSONB

from src.app.core import storage  # noqa: F401  adds the storage_objects table, for migrations
from src.app.core.db import Document, Repository, json_dumps, metadata, new_id, utcnow
from src.app.documents.status import DocumentStatus, allowed_sources

# ---- document ------------------------------------------------------------------


documents = Table(
    "documents",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("doc_type", String(64), nullable=False),
    Column("filename", String(255), nullable=False),
    Column("content_type", String(128), nullable=False),
    Column("size_bytes", Integer, nullable=False),
    Column("page_count", Integer, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("storage_key", String(512), nullable=False),
    # False when the caller asked not to match it against identical uploads (dedupe=false).
    Column("deduplicated", Boolean, nullable=False, server_default=text("true")),
    Column("status", String(32), nullable=False),
    # False once deleted. Deleted rows are kept for the audit trail.
    Column("active", Boolean, nullable=False, server_default=text("true")),
    Column("error", JSONB),
    Column("latest_extraction_id", String(40)),
    Column("extraction_options", JSONB),
    Column("extraction_attempts", Integer, nullable=False, server_default=text("0")),
    Column("source_deleted_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("deleted_at", DateTime(timezone=True)),
    Index("ix_documents_active_list", "active", text("id DESC")),
    Index("ix_documents_type_list", "doc_type", "active", text("id DESC")),
    # One live copy of the same file per type: re-uploads return the original.
    Index(
        "uq_documents_type_sha_active",
        "doc_type",
        "sha256",
        unique=True,
        postgresql_where=text("active AND deduplicated"),
    ),
)

_documents_c = documents.c
# Fields a status transition may set alongside the status.
_TRANSITION_FIELDS = {"error", "latest_extraction_id"}


class DocumentRepository(Repository):
    @staticmethod
    def new_document_id() -> str:
        return new_id("doc")

    async def create(self, document: Document) -> Document:
        now = utcnow()
        values = {**document, "status": DocumentStatus.UPLOADED, "active": True, "created_at": now, "updated_at": now}
        return await self._insert(insert(documents).values(**values).returning(documents))

    async def get(self, document_id: str) -> Document | None:
        return await self._one(select(documents).where(_documents_c.id == document_id, _documents_c.active))

    async def find_by_hash(self, doc_type: str, sha256: str) -> Document | None:
        return await self._one(
            select(documents).where(
                _documents_c.doc_type == doc_type,
                _documents_c.sha256 == sha256,
                _documents_c.active,
                _documents_c.deduplicated,
            )
        )

    async def list(
        self,
        *,
        limit: int,
        doc_type: str | None = None,
        before_id: str | None = None,
        statuses: list[DocumentStatus] | None = None,
        ids: list[str] | None = None,
    ) -> list[Document]:
        query = select(documents).where(_documents_c.active)
        if ids is not None:
            query = query.where(_documents_c.id.in_(ids))
        if doc_type:
            query = query.where(_documents_c.doc_type == doc_type)
        if before_id:
            query = query.where(_documents_c.id < before_id)
        if statuses:
            query = query.where(_documents_c.status.in_([str(s) for s in statuses]))
        return await self._all(query.order_by(_documents_c.id.desc()).limit(limit))

    async def transition(
        self, document_id: str, target: DocumentStatus, fields: dict[str, Any] | None = None
    ) -> Document | None:
        """
        Atomically move to `target` only from a status that allows it.
        Returns None if the document is gone or in a status that cannot move there.
        """
        fields = fields or {}
        if set(fields) - _TRANSITION_FIELDS:
            raise ValueError(f"A transition cannot set {sorted(set(fields) - _TRANSITION_FIELDS)}")
        return await self._one(
            update(documents)
            .where(
                _documents_c.id == document_id, _documents_c.active, _documents_c.status.in_(allowed_sources(target))
            )
            .values(**fields, status=target, updated_at=utcnow())
            .returning(documents)
        )

    async def queue_for_extraction(self, document_id: str, options: dict[str, Any]) -> Document | None:
        """
        Move to queued from any status that allows it, counting the attempt.
        None if the document is gone or already queued/processing.
        """
        return await self._one(
            update(documents)
            .where(
                _documents_c.id == document_id,
                _documents_c.active,
                _documents_c.status.in_(allowed_sources(DocumentStatus.QUEUED)),
            )
            .values(
                status=DocumentStatus.QUEUED,
                error=None,
                extraction_options=options,
                extraction_attempts=_documents_c.extraction_attempts + 1,
                updated_at=utcnow(),
            )
            .returning(documents)
        )

    async def soft_delete(self, document_id: str) -> Document | None:
        now = utcnow()
        return await self._one(
            update(documents)
            .where(_documents_c.id == document_id, _documents_c.active)
            .values(active=False, deleted_at=now, updated_at=now)
            .returning(documents)
        )

    # -- retention ------------------------------------------------------------

    async def with_source_older_than(self, cutoff: datetime, limit: int) -> list[str]:
        rows = await self._all(
            select(_documents_c.id)
            .where(_documents_c.created_at < cutoff, _documents_c.source_deleted_at.is_(None), _documents_c.active)
            .order_by(_documents_c.id)
            .limit(limit)
        )
        return [row["id"] for row in rows]

    async def mark_source_deleted(self, document_id: str) -> None:
        await self._run(update(documents).where(_documents_c.id == document_id).values(source_deleted_at=utcnow()))


# ---- database ------------------------------------------------------------------


extractions = Table(
    "extractions",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("document_id", String(40), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
    Column("doc_type", String(64), nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("options", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("status", String(32), nullable=False),
    Column("message", Text),
    Column("engine", String(64)),
    Column("model_version", String(128)),
    Column("engine_attempts", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("result", JSONB),
    # The master format the result was mapped from (src/extraction/master/model.py); null for
    # extractions made before it existed, and for failed ones.
    Column("master", JSONB),
    Column("fields", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("line_items", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("warnings", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("error", JSONB),
    Column("usage", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("request_id", String(64)),
    Column("trace_id", String(64)),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    # Field corrections: an optimistic-lock counter and the audit trail.
    Column("revision", Integer, nullable=False, server_default=text("0")),
    Column("corrections", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True)),
    Index("ix_extractions_document", "document_id", text("id DESC")),
)

_extractions_c = extractions.c
_CORRECTABLE = {"result", "master", "fields", "line_items"}


class ExtractionDB(Repository):
    async def create(self, record: dict[str, Any]) -> Document:
        values = {"id": new_id("ext"), **record, "created_at": utcnow()}
        return await self._insert(insert(extractions).values(**values).returning(extractions))

    async def get(self, extraction_id: str) -> Document | None:
        return await self._one(select(extractions).where(_extractions_c.id == extraction_id))

    async def apply_correction(
        self, extraction_id: str, *, revision: int, values: dict[str, Any], audit: dict[str, Any]
    ) -> Document | None:
        """Write a correction only if nobody else wrote one since `revision`. None on a lost race."""
        if set(values) - _CORRECTABLE:
            raise ValueError(f"Cannot correct {sorted(set(values) - _CORRECTABLE)}")
        return await self._one(
            sql_update(extractions)
            .where(_extractions_c.id == extraction_id, _extractions_c.revision == revision)
            .values(
                **values,
                updated_at=utcnow(),
                revision=_extractions_c.revision + 1,
                corrections=_extractions_c.corrections.concat(_jsonb_array(audit)),
            )
            .returning(extractions)
        )

    async def delete_for_document(self, document_id: str) -> int:
        return await self._run(delete(extractions).where(_extractions_c.document_id == document_id))


def _jsonb_array(item: dict[str, Any]) -> Any:
    """A one-element JSONB array holding `item`, for appending with ||."""
    return cast(literal(json_dumps([item])), JSONB)
