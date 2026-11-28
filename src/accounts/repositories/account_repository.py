"""Accounts: one per customer organisation. Users belong to exactly one account."""

from __future__ import annotations

from src.accounts.models.roles import AccountStatus
from src.common.db.repository import Document, Repository, new_id, utcnow


class AccountRepository(Repository):
    collection_name = "accounts"

    async def create(self, name: str) -> Document:
        document = {"_id": new_id("acc"), "name": name, "status": AccountStatus.ACTIVE, "created_at": utcnow()}
        await self.collection.insert_one(document)
        return document

    async def get(self, account_id: str) -> Document | None:
        return await self.collection.find_one({"_id": account_id})

    async def delete(self, account_id: str) -> None:
        await self.collection.delete_one({"_id": account_id})
