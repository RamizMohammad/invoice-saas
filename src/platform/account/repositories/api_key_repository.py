from __future__ import annotations

from datetime import datetime

from src.common.db.repository import Document, TenantScopedRepository, new_id, utcnow


class ApiKeyRepository(TenantScopedRepository):
    collection_name = "api_keys"

    async def create(self, tenant_id: str, *, name: str, prefix: str, key_hash: str, created_by: str) -> Document:
        return await self._insert(
            tenant_id,
            {
                "_id": new_id("key"),
                "name": name,
                "prefix": prefix,
                "key_hash": key_hash,
                "created_by": created_by,
                "created_at": utcnow(),
                "last_used_at": None,
                "revoked_at": None,
            },
        )

    async def list_active(self, tenant_id: str, *, limit: int = 100) -> list[Document]:
        return await self._find_many(tenant_id, {"revoked_at": None}, sort=[("created_at", -1)], limit=limit)

    async def count_active(self, tenant_id: str) -> int:
        return await self.collection.count_documents(self._scope(tenant_id, {"revoked_at": None}))

    async def revoke(self, tenant_id: str, key_id: str) -> Document | None:
        return await self._update_one(
            tenant_id, {"_id": key_id, "revoked_at": None}, {"$set": {"revoked_at": utcnow()}}
        )

    async def touch_last_used(self, tenant_id: str, key_id: str, *, older_than: datetime) -> None:
        """Record use, at most once per window, so a busy key is not a write per request."""
        await self.collection.update_one(
            self._scope(
                tenant_id,
                {"_id": key_id, "$or": [{"last_used_at": None}, {"last_used_at": {"$lt": older_than}}]},
            ),
            {"$set": {"last_used_at": utcnow()}},
        )

    # -- unscoped: establishes the tenant for an API call ---------------------

    async def find_by_prefix(self, prefix: str) -> Document | None:
        return await self.collection.find_one({"prefix": prefix})
