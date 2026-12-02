"""Connections the accounts app owns: its Postgres database, Redis (rate limits) and the extraction service client."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx2
from fastapi import Request
from redis.asyncio import Redis

from src.accounts.billing.razorpay import RazorpayClient
from src.accounts.extraction_client import ExtractionClient
from src.accounts.settings import AccountsSettings
from src.db.database import Database

logger = logging.getLogger(__name__)


@dataclass
class AccountsResources:
    settings: AccountsSettings
    database: Database
    redis: Redis
    extraction: ExtractionClient
    razorpay: RazorpayClient

    @classmethod
    def from_settings(
        cls,
        settings: AccountsSettings,
        *,
        extraction_transport: httpx2.AsyncBaseTransport | None = None,
        razorpay_transport: httpx2.AsyncBaseTransport | None = None,
    ) -> AccountsResources:
        return cls(
            settings=settings,
            database=Database(settings.database),
            redis=Redis.from_url(settings.redis.url),
            extraction=ExtractionClient(settings.extraction, transport=extraction_transport),
            razorpay=RazorpayClient(settings.razorpay, transport=razorpay_transport),
        )

    async def open(self) -> None:
        await self.database.connect()
        logger.info("Accounts resources opened")

    async def redis_ping(self) -> None:
        await self.redis.ping()

    async def close(self) -> None:
        for name, closer in (
            ("extraction client", self.extraction.close),
            ("razorpay client", self.razorpay.close),
            ("redis", self.redis.aclose),
            ("database", self.database.close),
        ):
            try:
                await closer()
            except Exception:
                logger.exception("Failed to close %s", name)


def get_accounts_resources(request: Request) -> AccountsResources:
    return request.app.state.resources
