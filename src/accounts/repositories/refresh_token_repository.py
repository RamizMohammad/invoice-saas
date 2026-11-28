from __future__ import annotations

from datetime import datetime

from pymongo import ReturnDocument

from src.common.db.repository import Document, Repository, new_id, utcnow


class RefreshTokenRepository(Repository):
    collection_name = "refresh_tokens"

    async def create(self, *, user_id: str, token_hash: str, expires_at: datetime) -> Document:
        document = {
            "_id": new_id("rft"),
            "user_id": user_id,
            "token_hash": token_hash,
            "expires_at": expires_at,
            "created_at": utcnow(),
            "revoked_at": None,
            "replaced_by": None,
        }
        await self.collection.insert_one(document)
        return document

    async def find_by_hash(self, token_hash: str) -> Document | None:
        return await self.collection.find_one({"token_hash": token_hash})

    async def revoke(self, token_id: str, *, replaced_by: str | None = None) -> Document | None:
        """Revoke one token. Returns None when it was already revoked (lost a race)."""
        return await self.collection.find_one_and_update(
            {"_id": token_id, "revoked_at": None},
            {"$set": {"revoked_at": utcnow(), "replaced_by": replaced_by}},
            return_document=ReturnDocument.AFTER,
        )

    async def revoke_all_for_user(self, user_id: str) -> int:
        result = await self.collection.update_many(
            {"user_id": user_id, "revoked_at": None}, {"$set": {"revoked_at": utcnow()}}
        )
        return result.modified_count
