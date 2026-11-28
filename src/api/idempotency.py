"""
Idempotency-Key support for POST /v1/extractions.

The first request with a key reserves it (state in_progress), runs, and
stores its status code and body. A retry with the same key and the same
request gets the stored response back, marked `Idempotent-Replayed: true`.

    same key, different request    422 idempotency_key_reused
    same key, first still running  409 idempotency_in_progress
    first request errored          the key is released, so a retry runs again

Keys are kept for API__IDEMPOTENCY_TTL_HOURS (24 h); the worker purges expired ones daily.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import Column, DateTime, Integer, String, Table, delete, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert

from src.common.db.metadata import metadata
from src.common.db.repository import Document, Repository, new_id, utcnow
from src.common.errors.exceptions import AppError, BadRequestError, ConflictError

idempotency_keys = Table(
    "idempotency_keys",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("key", String(255), nullable=False, unique=True),
    Column("fingerprint", String(64), nullable=False),
    Column("state", String(16), nullable=False),
    Column("status_code", Integer),
    Column("body", JSONB),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
)

_c = idempotency_keys.c

MAX_KEY_LENGTH = 255


class IdempotencyKeyReusedError(AppError):
    status_code, code = 422, "idempotency_key_reused"
    message = "This Idempotency-Key was already used with a different request."


class IdempotencyInProgressError(ConflictError):
    code = "idempotency_in_progress"
    message = "A request with this Idempotency-Key is still being processed. Retry shortly."


def check_key(key: str) -> str:
    key = key.strip()
    if not key or len(key) > MAX_KEY_LENGTH or not key.isprintable():
        raise BadRequestError(f"Idempotency-Key must be 1 to {MAX_KEY_LENGTH} printable characters.")
    return key


class IdempotencyRepository(Repository):
    async def reserve(self, key: str, fingerprint: str, ttl: timedelta) -> Document | None:
        """
        Reserve the key. Returns None when this request owns it now, or the
        stored record of an earlier completed request to replay.
        """
        now = utcnow()
        # An expired key is free again.
        await self._run(delete(idempotency_keys).where(_c.key == key, _c.expires_at <= now))
        inserted = await self._one(
            insert(idempotency_keys)
            .values(
                id=new_id("idem"),
                key=key,
                fingerprint=fingerprint,
                state="in_progress",
                created_at=now,
                expires_at=now + ttl,
            )
            .on_conflict_do_nothing(index_elements=["key"])
            .returning(_c.id)
        )
        if inserted is not None:
            return None

        existing = await self._one(select(idempotency_keys).where(_c.key == key))
        if existing is None:  # released between the insert and the read
            raise IdempotencyInProgressError()
        if existing["fingerprint"] != fingerprint:
            raise IdempotencyKeyReusedError()
        if existing["state"] != "completed":
            raise IdempotencyInProgressError()
        return existing

    async def complete(self, key: str, status_code: int, body: Any) -> None:
        await self._run(
            update(idempotency_keys)
            .where(_c.key == key)
            .values(state="completed", status_code=status_code, body=body, completed_at=utcnow())
        )

    async def release(self, key: str) -> None:
        await self._run(delete(idempotency_keys).where(_c.key == key, _c.state == "in_progress"))

    async def purge_expired(self) -> int:
        return await self._run(delete(idempotency_keys).where(_c.expires_at <= utcnow()))
