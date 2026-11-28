from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, insert, or_, select, update

from src.accounts.repositories.tables import api_keys
from src.common.db.repository import Document, Repository, new_id, utcnow

_c = api_keys.c


class ApiKeyRepository(Repository):
    async def create(self, account_id: str, *, name: str, prefix: str, key_hash: str, created_by: str) -> Document:
        values = {
            "id": new_id("key"),
            "account_id": account_id,
            "name": name,
            "prefix": prefix,
            "key_hash": key_hash,
            "created_by": created_by,
            "created_at": utcnow(),
        }
        return await self._insert(insert(api_keys).values(**values).returning(api_keys))

    async def list_active(self, account_id: str) -> list[Document]:
        return await self._all(
            select(api_keys)
            .where(_c.account_id == account_id, _c.revoked_at.is_(None))
            .order_by(_c.created_at.desc(), _c.id.desc())
        )

    async def count_active(self, account_id: str) -> int:
        row = await self._one(
            select(func.count().label("n")).where(_c.account_id == account_id, _c.revoked_at.is_(None))
        )
        return int(row["n"]) if row else 0

    async def revoke(self, account_id: str, key_id: str) -> Document | None:
        return await self._one(
            update(api_keys)
            .where(_c.id == key_id, _c.account_id == account_id, _c.revoked_at.is_(None))
            .values(revoked_at=utcnow())
            .returning(api_keys)
        )

    async def find_by_prefix(self, prefix: str) -> Document | None:
        """Establishes the account for a customer API call."""
        return await self._one(select(api_keys).where(_c.prefix == prefix))

    async def touch_last_used(self, key_id: str, *, older_than: datetime) -> None:
        """Record use at most once per window, so a busy key is not a write per request."""
        await self._run(
            update(api_keys)
            .where(_c.id == key_id, or_(_c.last_used_at.is_(None), _c.last_used_at < older_than))
            .values(last_used_at=utcnow())
        )
