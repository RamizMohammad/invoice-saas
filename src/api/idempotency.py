"""
Idempotency-Key support for POST /v1/extractions.

The first request with a key reserves it (state in_progress), runs, and
stores its status code and body. A retry with the same key and the same
request gets the stored response back, marked `Idempotent-Replayed: true`.

    same key, different request    422 idempotency_key_reused
    same key, first still running  409 idempotency_in_progress
    first request errored          the key is released, so a retry runs again

Keys are kept for API__IDEMPOTENCY_TTL_HOURS (24 h).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from pymongo import ASCENDING, IndexModel
from pymongo.errors import DuplicateKeyError

from src.common.db.repository import Document, Repository, new_id, utcnow
from src.common.errors.exceptions import AppError, BadRequestError, ConflictError

IDEMPOTENCY_INDEXES: dict[str, list[IndexModel]] = {
    "idempotency_keys": [
        IndexModel([("key", ASCENDING)], unique=True, name="key_unique"),
        IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0, name="expires_ttl"),
    ],
}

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
    collection_name = "idempotency_keys"

    async def reserve(self, key: str, fingerprint: str, ttl: timedelta) -> Document | None:
        """
        Reserve the key. Returns None when this request owns it now, or the
        stored record of an earlier completed request to replay.
        """
        for _ in range(2):  # a second try covers a record that expired between insert and read
            try:
                await self.collection.insert_one(
                    {
                        "_id": new_id("idem"),
                        "key": key,
                        "fingerprint": fingerprint,
                        "state": "in_progress",
                        "created_at": utcnow(),
                        "expires_at": utcnow() + ttl,
                    },
                )
                return None
            except DuplicateKeyError:
                existing = await self.collection.find_one({"key": key})
                if existing is None:
                    continue
                if existing["fingerprint"] != fingerprint:
                    raise IdempotencyKeyReusedError() from None
                if existing["state"] != "completed":
                    raise IdempotencyInProgressError() from None
                return existing
        raise IdempotencyInProgressError()

    async def complete(self, key: str, status_code: int, body: Any) -> None:
        await self.collection.update_one(
            {"key": key},
            {"$set": {"state": "completed", "status_code": status_code, "body": body, "completed_at": utcnow()}},
        )

    async def release(self, key: str) -> None:
        await self.collection.delete_one({"key": key, "state": "in_progress"})
