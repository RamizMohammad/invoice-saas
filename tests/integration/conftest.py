"""
Integration tests run against real MongoDB and Redis.

    docker compose up -d mongo redis
    pytest tests/integration

They are skipped when either service is unreachable. Each test gets its own
database and a flushed Redis, so tests never see each other's data.
"""

from __future__ import annotations

import os
import socket
import uuid
from collections.abc import Callable, Iterator
from urllib.parse import urlparse

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import SecretStr

from src.account.dependencies import CurrentApiKey
from src.common.auth.principal import Principal
from src.common.config.settings import (
    AppSettings,
    BillingSettings,
    Environment,
    MongoSettings,
    RateLimitSettings,
    RedisSettings,
    Settings,
    StorageSettings,
    UploadSettings,
    WebhookSettings,
)
from src.main import create_app

MONGO_URI = os.getenv("TEST_MONGO_URI", "mongodb://localhost:27017")
REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15")


def _reachable(url: str, default_port: int) -> bool:
    parsed = urlparse(url)
    try:
        with socket.create_connection((parsed.hostname or "localhost", parsed.port or default_port), timeout=0.5):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(
    not (_reachable(MONGO_URI, 27017) and _reachable(REDIS_URL, 6379)),
    reason="integration tests need MongoDB and Redis (docker compose up -d mongo redis)",
)

# A probe route for API-key auth; real API-key routes arrive with the public API.
probe_router = APIRouter()


@probe_router.get("/whoami")
async def whoami(principal: CurrentApiKey) -> dict[str, str | None]:
    return {"tenant_id": principal.tenant_id, "api_key_id": principal.api_key_id}


def _settings(
    tmp_path,
    *,
    requests_per_minute: int,
    auth_requests_per_minute: int,
    upload: UploadSettings | None,
    billing: BillingSettings | None = None,
    **extra,
) -> Settings:
    return Settings(
        **extra,
        upload=upload or UploadSettings(),
        billing=billing or BillingSettings(),
        app=AppSettings(environment=Environment.TEST),
        mongo=MongoSettings(uri=SecretStr(MONGO_URI), database=f"test_{uuid.uuid4().hex[:12]}"),
        redis=RedisSettings(url=SecretStr(REDIS_URL)),
        storage=StorageSettings(local_root=str(tmp_path / "storage")),
        # Webhook receivers in tests are httpx2.MockTransport handlers on made-up hosts.
        webhooks=WebhookSettings(allow_private_targets=True),
        rate_limit=RateLimitSettings(
            requests_per_minute=requests_per_minute, auth_requests_per_minute=auth_requests_per_minute
        ),
    )


@pytest.fixture
def make_api(tmp_path) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def _make(
        *,
        requests_per_minute: int = 1000,
        auth_requests_per_minute: int = 1000,
        upload: UploadSettings | None = None,
        billing: BillingSettings | None = None,
        **extra,
    ) -> TestClient:
        app = create_app(
            settings=_settings(
                tmp_path,
                requests_per_minute=requests_per_minute,
                auth_requests_per_minute=auth_requests_per_minute,
                upload=upload,
                billing=billing,
                **extra,
            )
        )
        app.include_router(probe_router, prefix="/test")
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        # Fresh rate-limit counters for every test.
        client.portal.call(app.state.resources.queue.pool.flushdb)
        return client

    yield _make

    for client in clients:
        resources = client.app.state.resources
        client.portal.call(resources.mongo.database.client.drop_database, resources.mongo.database.name)
        client.__exit__(None, None, None)


@pytest.fixture
def api(make_api) -> TestClient:
    return make_api()


def signup(client: TestClient, email: str, org: str = "Acme Traders") -> dict:
    response = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "name": "Test User", "organization_name": org},
    )
    assert response.status_code == 201, response.text
    return response.json()


def auth(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


__all__ = ["Principal", "auth", "signup"]
