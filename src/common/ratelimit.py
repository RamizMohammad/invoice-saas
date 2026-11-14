"""
Fixed-window rate limiting on Redis.

One counter per (scope, subject, minute). INCR and EXPIRE run in one pipeline,
so a counter never outlives its window. If Redis is unreachable the limiter
fails open and logs a warning: an outage of the limiter must not become an
outage of the API.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from redis.asyncio import Redis

from src.common.errors.exceptions import RateLimitedError

logger = logging.getLogger(__name__)

_WINDOW_SECONDS = 60


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    reset_in: int


class RateLimiter:
    def __init__(self, redis: Redis, *, enabled: bool = True) -> None:
        self._redis = redis
        self._enabled = enabled

    async def hit(self, scope: str, subject: str, limit: int) -> RateLimitResult:
        now = int(time.time())
        window = now // _WINDOW_SECONDS
        reset_in = _WINDOW_SECONDS - (now % _WINDOW_SECONDS)
        if not self._enabled:
            return RateLimitResult(True, limit, limit, reset_in)

        key = f"rl:{scope}:{subject}:{window}"
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, _WINDOW_SECONDS + 5)
                count, _ = await pipe.execute()
        except Exception as exc:
            logger.warning("Rate limiter unavailable, allowing request | scope=%s | detail=%s", scope, exc)
            return RateLimitResult(True, limit, limit, reset_in)

        return RateLimitResult(count <= limit, limit, max(limit - count, 0), reset_in)

    async def enforce(self, scope: str, subject: str, limit: int) -> RateLimitResult:
        result = await self.hit(scope, subject, limit)
        if not result.allowed:
            logger.info("Rate limit exceeded | scope=%s | limit=%d/min", scope, limit)
            raise RateLimitedError(
                f"Rate limit of {limit} requests per minute exceeded.",
                headers={"Retry-After": str(result.reset_in)},
            )
        return result
