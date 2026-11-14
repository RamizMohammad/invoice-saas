from __future__ import annotations

import time

from src.common.health.service import HealthService, HealthStatus


def test_health_ok_when_all_dependencies_respond(make_client):
    with make_client() as client:
        response = client.get("/api/public/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert set(body["checks"]) == {"mongo", "queue", "storage"}
    assert all(check["status"] == "ok" for check in body["checks"].values())


def test_health_503_and_no_error_detail_when_a_dependency_fails(make_client):
    with make_client(mongo="fail") as client:
        response = client.get("/api/public/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "down"
    assert body["checks"]["mongo"]["status"] == "down"
    assert body["checks"]["queue"]["status"] == "ok"
    # Connection errors can name internal hosts; they go to logs, not the response.
    assert "secret-host" not in response.text


async def test_hanging_check_is_cut_off_by_timeout():
    async def hang() -> None:
        import asyncio

        await asyncio.sleep(10)

    async def ok() -> None:
        return None

    service = HealthService({"slow": hang, "fast": ok}, timeout_seconds=0.1)
    started = time.perf_counter()
    report = await service.run()

    assert time.perf_counter() - started < 1
    assert report.status is HealthStatus.DOWN
    assert report.checks["slow"].status is HealthStatus.DOWN
    assert report.checks["fast"].status is HealthStatus.OK
