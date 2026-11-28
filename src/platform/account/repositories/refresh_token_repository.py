from __future__ import annotations

from datetime import datetime

from src.common.db.repository import Document, TenantScopedRepository, new_id, utcnow


class RefreshTokenRepository(TenantScopedRepository):
    collection_name = "refresh_tokens"

    async def create(self, tenant_id: str, *, user_id: str, token_hash: str, expires_at: datetime) -> Document:
        return await self._insert(
            tenant_id,
            {
                "_id": new_id("rft"),
                "user_id": user_id,
                "token_hash": token_hash,
                "expires_at": expires_at,
                "created_at": utcnow(),
                "revoked_at": None,
                "replaced_by": None,
            },
        )

    async def revoke(self, tenant_id: str, token_id: str, *, replaced_by: str | None = None) -> Document | None:
        """Revoke one token. Returns None when it was already revoked (lost a race)."""
        return await self._update_one(
            tenant_id,
            {"_id": token_id, "revoked_at": None},
            {"$set": {"revoked_at": utcnow(), "replaced_by": replaced_by}},
        )

    async def revoke_all_for_user(self, tenant_id: str, user_id: str) -> int:
        result = await self.collection.update_many(
            self._scope(tenant_id, {"user_id": user_id, "revoked_at": None}),
            {"$set": {"revoked_at": utcnow()}},
        )
        return result.modified_count

    # -- unscoped: the token itself is the credential -------------------------

    async def find_by_hash(self, token_hash: str) -> Document | None:
        return await self.collection.find_one({"token_hash": token_hash})
