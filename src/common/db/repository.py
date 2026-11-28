"""
Repository base and id helpers.

Each repository owns one collection. There is no tenant scoping: the
extraction service is the same for every caller. When users or tenants are
added later, an owner filter goes into these repositories in one place.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

Document = dict[str, Any]


def new_id(prefix: str) -> str:
    """Prefixed, time-ordered id, e.g. `doc_6736a0f1c2e4b5a9d8f7e6c1`."""
    return f"{prefix}_{ObjectId()}"


def utcnow() -> datetime:
    return datetime.now(UTC)


class Repository:
    collection_name: str

    def __init__(self, database: AsyncDatabase) -> None:
        self.collection: AsyncCollection = database[self.collection_name]
