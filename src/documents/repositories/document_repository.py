from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Table,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB

from src.common.db.metadata import metadata
from src.common.db.repository import Document, Repository, new_id, utcnow
from src.documents.models.document import DocumentStatus, allowed_sources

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

_c = documents.c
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
        return await self._one(select(documents).where(_c.id == document_id, _c.active))

    async def find_by_hash(self, doc_type: str, sha256: str) -> Document | None:
        return await self._one(
            select(documents).where(_c.doc_type == doc_type, _c.sha256 == sha256, _c.active, _c.deduplicated)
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
        query = select(documents).where(_c.active)
        if ids is not None:
            query = query.where(_c.id.in_(ids))
        if doc_type:
            query = query.where(_c.doc_type == doc_type)
        if before_id:
            query = query.where(_c.id < before_id)
        if statuses:
            query = query.where(_c.status.in_([str(s) for s in statuses]))
        return await self._all(query.order_by(_c.id.desc()).limit(limit))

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
            .where(_c.id == document_id, _c.active, _c.status.in_(allowed_sources(target)))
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
            .where(_c.id == document_id, _c.active, _c.status.in_(allowed_sources(DocumentStatus.QUEUED)))
            .values(
                status=DocumentStatus.QUEUED,
                error=None,
                extraction_options=options,
                extraction_attempts=_c.extraction_attempts + 1,
                updated_at=utcnow(),
            )
            .returning(documents)
        )

    async def soft_delete(self, document_id: str) -> Document | None:
        now = utcnow()
        return await self._one(
            update(documents)
            .where(_c.id == document_id, _c.active)
            .values(active=False, deleted_at=now, updated_at=now)
            .returning(documents)
        )

    # -- retention ------------------------------------------------------------

    async def with_source_older_than(self, cutoff: datetime, limit: int) -> list[str]:
        rows = await self._all(
            select(_c.id)
            .where(_c.created_at < cutoff, _c.source_deleted_at.is_(None), _c.active)
            .order_by(_c.id)
            .limit(limit)
        )
        return [row["id"] for row in rows]

    async def mark_source_deleted(self, document_id: str) -> None:
        await self._run(update(documents).where(_c.id == document_id).values(source_deleted_at=utcnow()))
