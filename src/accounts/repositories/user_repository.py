"""Users. Emails are unique across all accounts, so login needs only the email."""

from __future__ import annotations

from typing import Any

from pymongo import ReturnDocument

from src.common.db.repository import Document, Repository, new_id, utcnow


class UserRepository(Repository):
    collection_name = "users"

    async def create(self, account_id: str, *, email: str, name: str, password_hash: str, role: str) -> Document:
        document = {
            "_id": new_id("usr"),
            "account_id": account_id,
            "email": email,
            "name": name,
            "password_hash": password_hash,
            "role": role,
            "created_at": utcnow(),
            "last_login_at": None,
        }
        await self.collection.insert_one(document)
        return document

    async def get(self, user_id: str) -> Document | None:
        return await self.collection.find_one({"_id": user_id})

    async def get_member(self, account_id: str, user_id: str) -> Document | None:
        return await self.collection.find_one({"_id": user_id, "account_id": account_id})

    async def find_by_email(self, email: str) -> Document | None:
        return await self.collection.find_one({"email": email})

    async def email_exists(self, email: str) -> bool:
        return await self.collection.count_documents({"email": email}, limit=1) > 0

    async def list_members(self, account_id: str) -> list[Document]:
        cursor = self.collection.find({"account_id": account_id}).sort("created_at", 1)
        return await cursor.to_list()

    async def update(self, user_id: str, fields: dict[str, Any]) -> Document | None:
        return await self.collection.find_one_and_update(
            {"_id": user_id}, {"$set": fields}, return_document=ReturnDocument.AFTER
        )

    async def delete_member(self, account_id: str, user_id: str) -> bool:
        result = await self.collection.delete_one({"_id": user_id, "account_id": account_id})
        return result.deleted_count == 1
