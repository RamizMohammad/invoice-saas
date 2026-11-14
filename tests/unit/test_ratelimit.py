from __future__ import annotations

import pytest

from src.common.errors.exceptions import RateLimitedError
from src.common.ratelimit import RateLimiter


class _BrokenRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("redis down")


async def test_limiter_fails_open_when_redis_is_down():
    result = await RateLimiter(_BrokenRedis()).hit("tenant", "ten_1", 1)  # type: ignore[arg-type]
    assert result.allowed


async def test_disabled_limiter_never_blocks():
    limiter = RateLimiter(_BrokenRedis(), enabled=False)  # type: ignore[arg-type]
    for _ in range(5):
        await limiter.enforce("tenant", "ten_1", 1)


def test_rate_limited_error_carries_retry_after():
    error = RateLimitedError(headers={"Retry-After": "12"})
    assert error.status_code == 429
    assert error.headers == {"Retry-After": "12"}
    with pytest.raises(RateLimitedError):
        raise error
