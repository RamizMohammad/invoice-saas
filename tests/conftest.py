from __future__ import annotations

import asyncio
import os
import tempfile

# Keep importing src.app.documents.api from touching the working directory.
os.environ.setdefault("STORAGE__LOCAL_ROOT", tempfile.mkdtemp(prefix="extraction-test-"))
os.environ.setdefault("APP__ENVIRONMENT", "test")

from collections.abc import Awaitable, Callable

import pytest
from fastapi.testclient import TestClient

from src.app.core.connections import Resources
from src.app.core.storage import LocalStorage
from src.app.documents.api import create_app
from src.common.config import AppSettings, Environment, Settings


class FakeDependency:
    """Stands in for Database / JobQueue: a ping that can succeed, fail or hang."""

    def __init__(self, behaviour: str = "ok") -> None:
        self.behaviour = behaviour

    async def ping(self) -> None:
        if self.behaviour == "fail":
            raise ConnectionError("connection refused to secret-host:5432")
        if self.behaviour == "hang":
            await asyncio.sleep(10)

    async def connect(self) -> None: ...

    async def close(self) -> None: ...


@pytest.fixture
def settings() -> Settings:
    return Settings(app=AppSettings(environment=Environment.TEST, health_check_timeout=0.2))


@pytest.fixture
def make_client(settings: Settings, tmp_path) -> Callable[..., TestClient]:
    def _make(database: str = "ok", queue: str = "ok") -> TestClient:
        resources = Resources(
            settings=settings,
            database=FakeDependency(database),  # type: ignore[arg-type]
            queue=FakeDependency(queue),  # type: ignore[arg-type]
            storage=LocalStorage(tmp_path / "storage"),
        )
        return TestClient(create_app(settings=settings, resources=resources), raise_server_exceptions=False)

    return _make


AsyncCheck = Callable[[], Awaitable[None]]
