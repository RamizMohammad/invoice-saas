"""
Integration tests run against real PostgreSQL and Redis.

    docker compose up -d postgres redis
    pytest tests/integration

They are skipped when either service is unreachable. Each app's migrations
run once per session into a template database; every test then gets its own
copy of it (CREATE DATABASE ... TEMPLATE, fast) and a flushed Redis, so
tests never see each other's data.
"""

from __future__ import annotations

import asyncio
import os
import socket
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from src.common.config.settings import (
    AppSettings,
    DatabaseSettings,
    Environment,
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

PG = DatabaseSettings(
    host=os.getenv("TEST_POSTGRES_HOST", "localhost"),
    port=int(os.getenv("TEST_POSTGRES_PORT", "5432")),
    user=os.getenv("TEST_POSTGRES_USER", "postgres"),
    password=SecretStr(os.getenv("TEST_POSTGRES_PASSWORD", "postgres")),
    name="postgres",
)
REDIS = RedisSettings(
    host=os.getenv("TEST_REDIS_HOST", "localhost"), port=int(os.getenv("TEST_REDIS_PORT", "6379")), db=15
)
ROOT = Path(__file__).resolve().parents[2]


def _reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


_SERVICES_UP = _reachable(PG.host, PG.port) and _reachable(REDIS.host, REDIS.port)


def pytest_collection_modifyitems(config, items) -> None:
    if _SERVICES_UP:
        return
    skip = pytest.mark.skip(reason="integration tests need PostgreSQL and Redis (docker compose up -d postgres redis)")
    for item in items:
        if "tests/integration/" in str(item.fspath).replace("\\", "/"):
            item.add_marker(skip)


def _admin(sql: str) -> None:
    async def _run() -> None:
        connection = await asyncpg.connect(
            host=PG.host, port=PG.port, user=PG.user, password=PG.password.get_secret_value(), database="postgres"
        )
        try:
            await connection.execute(sql)
        finally:
            await connection.close()

    asyncio.run(_run())


def _url(name: str) -> str:
    return PG.url(database=name).render_as_string(hide_password=False)


def _migrated_template(app: str) -> Iterator[str]:
    name = f"test_template_{app}_{uuid.uuid4().hex[:8]}"
    _admin(f'CREATE DATABASE "{name}"')
    config = Config(str(ROOT / "alembic.ini"), ini_section=app)
    config.attributes["url"] = _url(name)
    command.upgrade(config, "head")
    yield name
    _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture(scope="session")
def extraction_template() -> Iterator[str]:
    yield from _migrated_template("extraction")


@pytest.fixture(scope="session")
def accounts_template() -> Iterator[str]:
    yield from _migrated_template("accounts")


@contextmanager
def _database_from(template: str) -> Iterator[str]:
    name = f"test_{uuid.uuid4().hex[:12]}"
    _admin(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')
    try:
        yield name
    finally:
        _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _database_settings(name: str) -> dict[str, Any]:
    return {**PG.model_dump(), "name": name}


@pytest.fixture
def make_api(tmp_path, extraction_template) -> Iterator[Callable[..., TestClient]]:
    clients: list[tuple[TestClient, Any]] = []

    def _make(**overrides) -> TestClient:
        database = _database_from(extraction_template)
        name = database.__enter__()
        settings = Settings(
            _env_file=None,
            **{
                "app": AppSettings(environment=Environment.TEST),
                "database": DatabaseSettings(**_database_settings(name)),
                "redis": REDIS,
                "storage": StorageSettings(local_root=str(tmp_path / "storage")),
                **overrides,
            },
        )
        app = create_app(settings=settings)
        client = TestClient(app)
        client.__enter__()
        clients.append((client, database))
        client.portal.call(app.state.resources.queue.pool.flushdb)
        return client

    yield _make

    for client, database in clients:
        client.__exit__(None, None, None)
        database.__exit__(None, None, None)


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
    form = {"doc_type": kwargs.pop("doc_type", "invoice")}
    if "dedupe" in kwargs:
        form["dedupe"] = str(kwargs.pop("dedupe")).lower()
    return api.post("/v1/extractions", headers=headers, files={"file": (filename, data, content_type)}, data=form)


def run_worker(api, document_id: str):
    """What the arq task does, without a worker process."""
    service = build_extraction_service(api.app.state.resources)
    return api.portal.call(service.run, document_id)


def _query(client, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    async def _run() -> list[dict[str, Any]]:
        async with client.app.state.resources.database.engine.connect() as connection:
            result = await connection.execute(text(sql), params)
            return [dict(row._mapping) for row in result]

    return client.portal.call(_run)


def rows(client, table: str, **where: Any) -> list[dict[str, Any]]:
    """Every row of `table` matching the equality filters, oldest id first."""
    clause = " AND ".join(f"{column} = :{column}" for column in where) or "TRUE"
    return _query(client, f"SELECT * FROM {table} WHERE {clause} ORDER BY id", where)


def row(client, table: str, **where: Any) -> dict[str, Any] | None:
    found = rows(client, table, **where)
    return found[0] if found else None


def count(client, table: str, **where: Any) -> int:
    return len(rows(client, table, **where))


# --------------------------------------------------------------------------
# Accounts app
# --------------------------------------------------------------------------

PASSWORD = "correct-horse-battery"


@pytest.fixture
def accounts(accounts_template) -> Iterator[TestClient]:
    from src.accounts.main import create_app as create_accounts_app
    from src.accounts.settings import AccountsAppSettings, AccountsDatabaseSettings, AccountsSettings

    with _database_from(accounts_template) as name:
        settings = AccountsSettings(
            _env_file=None,
            app=AccountsAppSettings(environment=Environment.TEST),
            database=AccountsDatabaseSettings(**_database_settings(name)),
            redis=REDIS,
        )
        app = create_accounts_app(settings=settings)
        with TestClient(app) as client:
            client.portal.call(app.state.resources.redis.flushdb)
            yield client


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


# --------------------------------------------------------------------------
# Both apps together: the accounts app forwarding to the extraction service
# --------------------------------------------------------------------------

SERVICE_KEY = "service-key-" + "x" * 32


@pytest.fixture
def platform(tmp_path, extraction_template, accounts_template) -> Iterator[TestClient]:
    """
    The accounts app, whose extraction client calls a real extraction app in
    process. Both run on the accounts client's event loop. The extraction app
    is reachable as `client.extraction_app` (for running the worker).
    """
    import httpx2

    from src.accounts.extraction_client import ExtractionClient
    from src.accounts.main import create_app as create_accounts_app
    from src.accounts.resources import AccountsResources
    from src.accounts.settings import (
        AccountsAppSettings,
        AccountsDatabaseSettings,
        AccountsSettings,
        ExtractionServiceSettings,
        PlanSettings,
    )
    from src.common.config.settings import ApiSettings

    with _database_from(extraction_template) as extraction_db, _database_from(accounts_template) as accounts_db:
        extraction_app = create_app(
            settings=Settings(
                _env_file=None,
                app=AppSettings(environment=Environment.TEST),
                database=DatabaseSettings(**_database_settings(extraction_db)),
                redis=REDIS,
                storage=StorageSettings(local_root=str(tmp_path / "storage")),
                api=ApiSettings(key=SecretStr(SERVICE_KEY)),
            )
        )
        settings = AccountsSettings(
            _env_file=None,
            app=AccountsAppSettings(environment=Environment.TEST),
            database=AccountsDatabaseSettings(**_database_settings(accounts_db)),
            redis=REDIS,
            extraction=ExtractionServiceSettings(url="http://extraction", api_key=SecretStr(SERVICE_KEY)),
            plans=PlanSettings(monthly_documents={"free": 50, "tiny": 2, "unlimited": None}),
        )
        resources = AccountsResources.from_settings(settings)
        resources.extraction = ExtractionClient(settings.extraction, transport=httpx2.ASGITransport(app=extraction_app))
        app = create_accounts_app(settings=settings, resources=resources)
        with TestClient(app) as client:
            extraction_resources = extraction_app.state.resources
            client.portal.call(extraction_resources.open)
            client.portal.call(resources.redis.flushdb)
            client.extraction_app = extraction_app
            try:
                yield client
            finally:
                client.portal.call(extraction_resources.close)


def run_platform_worker(client, extraction_id: str):
    service = build_extraction_service(client.extraction_app.state.resources)
    return client.portal.call(service.run, extraction_id)


def set_plan(client, account_id: str, plan: str) -> None:
    from src.accounts.repositories.account_repository import AccountRepository

    client.portal.call(AccountRepository(client.app.state.resources.database).set_plan, account_id, plan)
