"""Accounts: one per customer organisation. Users belong to exactly one account."""

from __future__ import annotations

from sqlalchemy import delete, insert, select

from src.accounts.models.roles import AccountStatus
from src.accounts.repositories.tables import accounts
from src.common.db.repository import Document, Repository, new_id, utcnow


class AccountRepository(Repository):
    async def create(self, name: str) -> Document:
        values = {"id": new_id("acc"), "name": name, "status": AccountStatus.ACTIVE, "created_at": utcnow()}
        return await self._insert(insert(accounts).values(**values).returning(accounts))

    async def get(self, account_id: str) -> Document | None:
        return await self._one(select(accounts).where(accounts.c.id == account_id))

    async def delete(self, account_id: str) -> None:
        await self._run(delete(accounts).where(accounts.c.id == account_id))
