"""
Repository base and id helpers.

Each repository owns one table and returns plain dicts (column name -> value),
so services never see SQLAlchemy. There is no tenant scoping in the
extraction service: it is the same for every caller.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Executable
from sqlalchemy.exc import IntegrityError

from src.common.db.database import Database

Document = dict[str, Any]


class DuplicateError(Exception):
    """A unique constraint rejected the write (e.g. the same file uploaded twice at once)."""


def new_id(prefix: str) -> str:
    """Prefixed, time-ordered id, e.g. `doc_019a4c3e2f10a1b2c3d4e5f6`: 12 hex of milliseconds, 12 random."""
    return f"{prefix}_{time.time_ns() // 1_000_000:012x}{secrets.token_hex(6)}"


def utcnow() -> datetime:
    return datetime.now(UTC)


def _as_dict(row: Any) -> Document | None:
    return dict(row._mapping) if row is not None else None


class Repository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def _one(self, statement: Executable) -> Document | None:
        """Run a statement and return its first row (or None). Commits."""
        async with self.database.engine.begin() as connection:
            result = await connection.execute(statement)
            return _as_dict(result.first())

    async def _all(self, statement: Executable) -> list[Document]:
        async with self.database.engine.connect() as connection:
            result = await connection.execute(statement)
            return [dict(row._mapping) for row in result]

    async def _run(self, statement: Executable) -> int:
        """Run a write and return the number of rows it touched. Commits."""
        async with self.database.engine.begin() as connection:
            result = await connection.execute(statement)
            return result.rowcount

    async def _insert(self, statement: Executable) -> Document:
        try:
            row = await self._one(statement)
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23505" or "unique" in str(exc.orig).lower():
                raise DuplicateError(str(exc.orig)) from exc
            raise
        assert row is not None
        return row


def only(fields: Mapping[str, Any], allowed: set[str]) -> dict[str, Any]:
    """Guard against writing a key that is not a column."""
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"Unknown columns: {sorted(unknown)}")
    return dict(fields)
