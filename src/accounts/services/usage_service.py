"""Monthly document allowance per plan, counted per calendar month (UTC)."""

from __future__ import annotations

from datetime import UTC, datetime

from src.accounts.models.responses import UsageResponse
from src.accounts.repositories.usage_repository import UsageRepository
from src.accounts.services.member_service import Caller
from src.accounts.settings import PlanSettings
from src.common.db.repository import utcnow
from src.common.errors.exceptions import AppError


class UsageLimitError(AppError):
    status_code, code = 402, "usage_limit_reached"
    message = "This account has used all documents in its plan for this month."


def month_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    now = now or utcnow()
    start = datetime(now.year, now.month, 1, tzinfo=UTC)
    end = datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=UTC)
    return start, end


class UsageService:
    def __init__(self, *, repository: UsageRepository, plans: PlanSettings) -> None:
        self._usage = repository
        self._plans = plans

    async def reserve(self, caller: Caller, doc_type: str) -> str:
        """Take one document of this month's allowance, or raise UsageLimitError."""
        start, end = month_bounds()
        limit = self._plans.limit(caller.account["plan"])
        event_id = await self._usage.reserve(
            caller.account_id,
            since=start,
            limit=limit,
            doc_type=doc_type,
            user_id=caller.user_id,
            api_key_id=caller.api_key_id,
        )
        if event_id is None:
            raise UsageLimitError(
                details={"plan": caller.account["plan"], "documents_limit": limit, "resets_at": end.isoformat()}
            )
        return event_id

    async def confirm(self, event_id: str, *, extraction_id: str, pages: int) -> None:
        await self._usage.confirm(event_id, extraction_id=extraction_id, pages=pages)

    async def release(self, event_id: str) -> None:
        await self._usage.release(event_id)

    async def refund(self, caller: Caller, extraction_id: str) -> None:
        await self._usage.refund_extraction(caller.account_id, extraction_id)

    async def current(self, caller: Caller) -> UsageResponse:
        start, end = month_bounds()
        totals = await self._usage.totals(caller.account_id, since=start)
        limit = self._plans.limit(caller.account["plan"])
        used = int(totals["documents"])
        return UsageResponse(
            plan=caller.account["plan"],
            period_start=start,
            period_end=end,
            documents_used=used,
            documents_limit=limit,
            documents_remaining=None if limit is None else max(limit - used, 0),
            pages_used=int(totals["pages"]),
        )
