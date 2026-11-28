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
from contextlib import contextmanager
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from src.common.config.settings import (
    AppSettings,
    Environment,
    MongoSettings,
    RedisSettings,
    Settings,
    StorageSettings,
)
from src.document_types.invoice.extraction.pipeline import InvoiceExtractor
from src.document_types.invoice.qr.file_processor import FileProcessor
from src.extraction.engines.router import EngineRouter, EngineSlot
from src.extraction.registry import override_extractor
from src.extraction.services.factory import build_extraction_service
from src.main import create_app
from tests.fakes import FakeEngine

MONGO_URI = os.getenv("TEST_MONGO_URI", "mongodb://localhost:27017")
REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15")


def _reachable(url: str, default_port: int) -> bool:
    parsed = urlparse(url)
    try:
        with socket.create_connection((parsed.hostname or "localhost", parsed.port or default_port), timeout=0.5):
            return True
    except OSError:
        return False


_SERVICES_UP = _reachable(MONGO_URI, 27017) and _reachable(REDIS_URL, 6379)


def pytest_collection_modifyitems(config, items) -> None:
    if _SERVICES_UP:
        return
    skip = pytest.mark.skip(reason="integration tests need MongoDB and Redis (docker compose up -d mongo redis)")
    for item in items:
        if "tests/integration/" in str(item.fspath).replace("\\", "/"):
            item.add_marker(skip)


@pytest.fixture
def make_api(tmp_path) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def _make(**overrides) -> TestClient:
        settings = Settings(
            _env_file=None,
            **{
                "app": AppSettings(environment=Environment.TEST),
                "mongo": MongoSettings(uri=SecretStr(MONGO_URI), database=f"test_{uuid.uuid4().hex[:12]}"),
                "redis": RedisSettings(url=SecretStr(REDIS_URL)),
                "storage": StorageSettings(local_root=str(tmp_path / "storage")),
                **overrides,
            },
        )
        app = create_app(settings=settings)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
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


# --------------------------------------------------------------------------
# Helpers shared by the integration tests
# --------------------------------------------------------------------------


@contextmanager
def engines(*fakes: FakeEngine):
    """Run invoices through these fake engines, in fallback order."""
    extractor = InvoiceExtractor(
        EngineRouter([EngineSlot(fake, 5) for fake in fakes]), FileProcessor(pdf_dpi=100), default_confidence=0.85
    )
    with override_extractor("invoice", extractor):
        yield


def create(api, data: bytes, filename: str = "invoice.pdf", content_type: str = "application/pdf", **kwargs):
    """POST /v1/extractions with one file."""
    headers = kwargs.pop("headers", {})
    doc_type = kwargs.pop("doc_type", "invoice")
    return api.post(
        "/v1/extractions",
        headers=headers,
        files={"file": (filename, data, content_type)},
        data={"doc_type": doc_type},
    )


def run_worker(api, document_id: str):
    """What the arq task does, without a worker process."""
    service = build_extraction_service(api.app.state.resources)
    return api.portal.call(service.run, document_id)


def db(api):
    return api.app.state.resources.mongo.database


# --------------------------------------------------------------------------
# Accounts app
# --------------------------------------------------------------------------

PASSWORD = "correct-horse-battery"


@pytest.fixture
def accounts() -> Iterator[TestClient]:
    from src.accounts.main import create_app as create_accounts_app
    from src.accounts.settings import AccountsAppSettings, AccountsMongoSettings, AccountsSettings

    settings = AccountsSettings(
        _env_file=None,
        app=AccountsAppSettings(environment=Environment.TEST),
        mongo=AccountsMongoSettings(uri=SecretStr(MONGO_URI), database=f"test_acc_{uuid.uuid4().hex[:12]}"),
        redis=RedisSettings(url=SecretStr(REDIS_URL)),
    )
    app = create_accounts_app(settings=settings)
    with TestClient(app) as client:
        resources = app.state.resources
        client.portal.call(resources.redis.flushdb)
        yield client
        client.portal.call(resources.mongo.database.client.drop_database, resources.mongo.database.name)


def signup(client, email: str, org: str = "Acme Traders", password: str = PASSWORD) -> dict:
    response = client.post(
        "/api/auth/signup",
        json={"email": email, "password": password, "name": "Test User", "organization_name": org},
    )
    assert response.status_code == 201, response.text
    return response.json()


def login(client, email: str, password: str = PASSWORD) -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def bearer(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}
