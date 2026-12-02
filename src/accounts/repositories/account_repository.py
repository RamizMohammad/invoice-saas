"""Accounts: one per customer organisation. Users belong to exactly one account."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, insert, select, update

from src.accounts.models.roles import AccountStatus
from src.accounts.repositories.tables import accounts
from src.db.repository import Document, Repository, new_id, utcnow


class AccountRepository(Repository):
    async def create(self, name: str, *, plan: str) -> Document:
        values = {
            "id": new_id("acc"),
            "name": name,
            "status": AccountStatus.ACTIVE,
            "plan": plan,
            "created_at": utcnow(),
        }
        return await self._insert(insert(accounts).values(**values).returning(accounts))

    async def get(self, account_id: str) -> Document | None:
        return await self._one(select(accounts).where(accounts.c.id == account_id))

    async def set_plan(self, account_id: str, plan: str) -> Document | None:
        return await self._one(
            update(accounts).where(accounts.c.id == account_id).values(plan=plan).returning(accounts)
        )

    async def get_by_subscription(self, subscription_id: str) -> Document | None:
        return await self._one(select(accounts).where(accounts.c.subscription_id == subscription_id))

    async def update_billing(self, account_id: str, **values: Any) -> Document | None:
        """Sets any of plan, subscription_id, subscription_plan, subscription_status, subscription_current_end."""
        allowed = {"plan", "subscription_id", "subscription_plan", "subscription_status", "subscription_current_end"}
        unknown = set(values) - allowed
        if unknown:
            raise ValueError(f"Not billing columns: {sorted(unknown)}")
        return await self._one(update(accounts).where(accounts.c.id == account_id).values(**values).returning(accounts))

    async def delete(self, account_id: str) -> None:
        await self._run(delete(accounts).where(accounts.c.id == account_id))
