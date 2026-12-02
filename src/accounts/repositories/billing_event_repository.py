"""Razorpay webhook events already applied, so a retried delivery is applied once."""

from __future__ import annotations

from sqlalchemy.dialects.postgresql import insert

from src.accounts.repositories.tables import billing_events
from src.db.repository import Repository, utcnow


class BillingEventRepository(Repository):
    async def claim(self, event_id: str, *, event: str, subscription_id: str | None) -> bool:
        """True the first time an event id is seen; False for a repeat delivery."""
        statement = (
            insert(billing_events)
            .values(id=event_id, event=event, subscription_id=subscription_id, created_at=utcnow())
            .on_conflict_do_nothing(index_elements=["id"])
        )
        return await self._run(statement) == 1
