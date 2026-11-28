"""
Usage events: one per counted upload.

A slot is reserved before the upload is forwarded, under a per-account
transaction lock, so concurrent uploads cannot go past the limit. The slot
is filled in once the extraction service accepts the file, or released if
it does not.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, insert, select, text, update

from src.accounts.repositories.tables import usage_events
from src.common.db.repository import Document, Repository, new_id, utcnow

_c = usage_events.c


class UsageRepository(Repository):
    async def reserve(
        self,
        account_id: str,
        *,
        since: datetime,
        limit: int | None,
        doc_type: str,
        user_id: str | None,
        api_key_id: str | None,
    ) -> str | None:
        """Take one document of this period's allowance. None when the limit is reached."""
        async with self.database.engine.begin() as connection:
            await connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"usage:{account_id}"})
            if limit is not None:
                used = await connection.scalar(
                    select(func.count()).where(_c.account_id == account_id, _c.created_at >= since)
                )
                if used >= limit:
                    return None
            event_id = new_id("use")
            await connection.execute(
                insert(usage_events).values(
                    id=event_id,
                    account_id=account_id,
                    user_id=user_id,
                    api_key_id=api_key_id,
                    doc_type=doc_type,
                    created_at=utcnow(),
                )
            )
            return event_id

    async def confirm(self, event_id: str, *, extraction_id: str, pages: int) -> None:
        await self._run(update(usage_events).where(_c.id == event_id).values(extraction_id=extraction_id, pages=pages))

    async def release(self, event_id: str) -> None:
        await self._run(delete(usage_events).where(_c.id == event_id))

    async def refund_extraction(self, account_id: str, extraction_id: str) -> None:
        """A failed extraction that is replaced by a fresh upload does not count twice."""
        await self._run(delete(usage_events).where(_c.account_id == account_id, _c.extraction_id == extraction_id))

    async def totals(self, account_id: str, *, since: datetime) -> Document:
        row = await self._one(
            select(func.count().label("documents"), func.coalesce(func.sum(_c.pages), 0).label("pages")).where(
                _c.account_id == account_id, _c.created_at >= since
            )
        )
        return row or {"documents": 0, "pages": 0}
