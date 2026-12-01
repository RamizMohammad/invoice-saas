"""
Dependency health checks.

All checks run concurrently, each bounded by a timeout, so one hung
dependency cannot make /health hang. Failure details are logged, never
returned: the endpoint is public, and connection errors can leak hostnames.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum

logger = logging.getLogger(__name__)

Check = Callable[[], Awaitable[None]]


class HealthStatus(StrEnum):
    OK = "ok"
    DOWN = "down"


@dataclass(frozen=True)
class CheckResult:
    status: HealthStatus
    latency_ms: float


@dataclass(frozen=True)
class HealthReport:
    status: HealthStatus
    checks: dict[str, CheckResult]


class HealthService:
    def __init__(self, checks: Mapping[str, Check], timeout_seconds: float) -> None:
        self._checks = dict(checks)
        self._timeout = timeout_seconds

    async def run(self) -> HealthReport:
        names = list(self._checks)
        results = await asyncio.gather(*(self._run_one(name) for name in names))
        checks = dict(zip(names, results, strict=True))
        overall = HealthStatus.OK if all(r.status is HealthStatus.OK for r in results) else HealthStatus.DOWN
        return HealthReport(status=overall, checks=checks)

    async def _run_one(self, name: str) -> CheckResult:
        started = time.perf_counter()
        try:
            await asyncio.wait_for(self._checks[name](), timeout=self._timeout)
            status = HealthStatus.OK
        except Exception as exc:
            status = HealthStatus.DOWN
            logger.warning(
                "Health check failed | check=%s | exception_type=%s | detail=%s",
                name,
                type(exc).__qualname__,
                exc,
            )
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return CheckResult(status=status, latency_ms=latency_ms)
