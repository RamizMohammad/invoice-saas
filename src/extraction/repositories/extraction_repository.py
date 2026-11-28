"""
Extraction records: one per extraction run of a document, with the engine,
attempts, status, the nested result, the flat fields with confidence, usage
(pages, tokens, cost) and, internally, the error detail. A re-extract adds a
record; the document points at its latest successful one. Deleted with the
document.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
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
)
from sqlalchemy import update as sql_update
from sqlalchemy.dialects.postgresql import JSONB

from src.common.db.database import json_dumps
from src.common.db.metadata import metadata
from src.common.db.repository import Document, Repository, new_id, utcnow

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

_c = extractions.c
_CORRECTABLE = {"result", "fields", "line_items"}


class ExtractionRepository(Repository):
    async def create(self, record: dict[str, Any]) -> Document:
        values = {"id": new_id("ext"), **record, "created_at": utcnow()}
        return await self._insert(insert(extractions).values(**values).returning(extractions))

    async def get(self, extraction_id: str) -> Document | None:
        return await self._one(select(extractions).where(_c.id == extraction_id))

    async def apply_correction(
        self, extraction_id: str, *, revision: int, values: dict[str, Any], audit: dict[str, Any]
    ) -> Document | None:
        """Write a correction only if nobody else wrote one since `revision`. None on a lost race."""
        if set(values) - _CORRECTABLE:
            raise ValueError(f"Cannot correct {sorted(set(values) - _CORRECTABLE)}")
        return await self._one(
            sql_update(extractions)
            .where(_c.id == extraction_id, _c.revision == revision)
            .values(
                **values,
                updated_at=utcnow(),
                revision=_c.revision + 1,
                corrections=_c.corrections.concat(_jsonb_array(audit)),
            )
            .returning(extractions)
        )

    async def delete_for_document(self, document_id: str) -> int:
        return await self._run(delete(extractions).where(_c.document_id == document_id))


def _jsonb_array(item: dict[str, Any]) -> Any:
    """A one-element JSONB array holding `item`, for appending with ||."""
    return cast(literal(json_dumps([item])), JSONB)
