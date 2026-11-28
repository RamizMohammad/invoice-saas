"""Users. Emails are unique across all accounts, so login needs only the email."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, exists, insert, select, update

from src.accounts.repositories.tables import users
from src.common.db.repository import Document, Repository, new_id, only, utcnow

_c = users.c
_UPDATABLE = {"name", "password_hash", "role", "last_login_at"}


class UserRepository(Repository):
    async def create(self, account_id: str, *, email: str, name: str, password_hash: str, role: str) -> Document:
        values = {
            "id": new_id("usr"),
            "account_id": account_id,
            "email": email,
            "name": name,
            "password_hash": password_hash,
            "role": role,
            "created_at": utcnow(),
        }
        return await self._insert(insert(users).values(**values).returning(users))

    async def get(self, user_id: str) -> Document | None:
        return await self._one(select(users).where(_c.id == user_id))

    async def get_member(self, account_id: str, user_id: str) -> Document | None:
        return await self._one(select(users).where(_c.id == user_id, _c.account_id == account_id))

    async def find_by_email(self, email: str) -> Document | None:
        return await self._one(select(users).where(_c.email == email))

    async def email_exists(self, email: str) -> bool:
        row = await self._one(select(exists().where(_c.email == email).label("found")))
        return bool(row and row["found"])

    async def list_members(self, account_id: str) -> list[Document]:
        return await self._all(select(users).where(_c.account_id == account_id).order_by(_c.created_at, _c.id))

    async def update(self, user_id: str, fields: dict[str, Any]) -> Document | None:
        return await self._one(
            update(users).where(_c.id == user_id).values(**only(fields, _UPDATABLE)).returning(users)
        )

    async def delete_member(self, account_id: str, user_id: str) -> bool:
        return await self._run(delete(users).where(_c.id == user_id, _c.account_id == account_id)) == 1
