from __future__ import annotations

from typing import Any

from src.common.db.repository import Document, TenantScopedRepository, new_id, utcnow


class UserRepository(TenantScopedRepository):
    collection_name = "users"

    async def create(self, tenant_id: str, *, email: str, name: str, password_hash: str, role: str) -> Document:
        return await self._insert(
            tenant_id,
            {
                "_id": new_id("usr"),
                "email": email,
                "name": name,
                "password_hash": password_hash,
                "role": role,
                "created_at": utcnow(),
                "last_login_at": None,
            },
        )

    async def get(self, tenant_id: str, user_id: str) -> Document | None:
        return await self._find_one(tenant_id, {"_id": user_id})

    async def update(self, tenant_id: str, user_id: str, fields: dict[str, Any]) -> Document | None:
        return await self._update_one(tenant_id, {"_id": user_id}, {"$set": fields})

    # -- unscoped: establishes the tenant at login ---------------------------

    async def find_by_email_for_login(self, email: str) -> Document | None:
        return await self.collection.find_one({"email": email})

    async def email_exists(self, email: str) -> bool:
        return await self.collection.count_documents({"email": email}, limit=1) > 0
