"""
Tenant-scoped repository base.

Tenant isolation is enforced here, not in route code: every read and write
goes through `_scope()`, which puts `tenant_id` into the filter and refuses
an empty one. A route cannot forget the tenant, because the methods do not
accept a filter without it.

The only unscoped lookups are the ones that *establish* the tenant (login by
email, API key by prefix, refresh token by hash). They live in the concrete
repositories, named for what they do, never as a generic escape hatch.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

Document = dict[str, Any]


def new_id(prefix: str) -> str:
    """Prefixed, time-ordered id, e.g. `key_6736a0f1c2e4b5a9d8f7e6c1`."""
    return f"{prefix}_{ObjectId()}"


def utcnow() -> datetime:
    return datetime.now(UTC)


class TenantScopedRepository:
    collection_name: str

    def __init__(self, database: AsyncDatabase) -> None:
        self.collection: AsyncCollection = database[self.collection_name]

    @staticmethod
    def _scope(tenant_id: str, query: Mapping[str, Any] | None = None) -> Document:
        if not tenant_id:
            raise ValueError("tenant_id is required for a tenant-scoped query")
        scoped = dict(query or {})
        if "tenant_id" in scoped and scoped["tenant_id"] != tenant_id:
            raise ValueError("query tenant_id does not match the scope")
        scoped["tenant_id"] = tenant_id
        return scoped

    async def _insert(self, tenant_id: str, document: Document) -> Document:
        if not tenant_id:
            raise ValueError("tenant_id is required for a tenant-scoped insert")
        document = {**document, "tenant_id": tenant_id}
        await self.collection.insert_one(document)
        return document

    async def _find_one(self, tenant_id: str, query: Mapping[str, Any]) -> Document | None:
        return await self.collection.find_one(self._scope(tenant_id, query))

    async def _find_many(
        self,
        tenant_id: str,
        query: Mapping[str, Any] | None = None,
        *,
        sort: list[tuple[str, int]] | None = None,
        limit: int = 100,
    ) -> list[Document]:
        cursor = self.collection.find(self._scope(tenant_id, query), sort=sort, limit=limit)
        return await cursor.to_list(length=limit)

    async def _update_one(self, tenant_id: str, query: Mapping[str, Any], update: Mapping[str, Any]) -> Document | None:
        return await self.collection.find_one_and_update(
            self._scope(tenant_id, query), update, return_document=ReturnDocument.AFTER
        )
