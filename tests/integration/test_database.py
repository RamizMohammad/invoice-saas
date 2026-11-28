"""Postgres specifics: migrations match the code, retention, expired idempotency keys."""

from __future__ import annotations

from datetime import timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import update

from src.api.idempotency import IdempotencyRepository, idempotency_keys
from src.common.config.settings import RetentionSettings
from src.common.db.repository import new_id, utcnow
from src.documents.repositories.document_repository import DocumentRepository, documents
from src.documents.services.retention import apply_retention
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import ROOT, _url, create, engines, row


@pytest.mark.parametrize("app", ["extraction", "accounts"])
def test_migrations_match_the_tables_in_code(app, request):
    template = request.getfixturevalue(f"{app}_template")
    config = Config(str(ROOT / "alembic.ini"), ini_section=app)
    config.attributes["url"] = _url(template)
    command.check(config)  # raises if a model change has no migration


def _run(api, coroutine_function, *args):
    return api.portal.call(coroutine_function, *args)


def test_retention_removes_old_sources_only(api):
    with engines(FakeEngine("gemini")):
        old = create(api, make_pdf("Invoice No: OLD-1")).json()["id"]
        new = create(api, make_pdf("Invoice No: NEW-1")).json()["id"]
    resources = api.app.state.resources
    repository = DocumentRepository(resources.database)

    async def _age(document_id: str) -> None:
        async with resources.database.engine.begin() as connection:
            await connection.execute(
                update(documents).where(documents.c.id == document_id).values(created_at=utcnow() - timedelta(days=40))
            )

    _run(api, _age, old)
    removed = _run(api, apply_retention, repository, resources.storage, RetentionSettings(delete_source_after_days=30))
    assert removed == 1
    assert row(api, "documents", id=old)["source_deleted_at"] is not None
    assert row(api, "documents", id=new)["source_deleted_at"] is None
    # The record stays readable.
    assert api.get(f"/v1/extractions/{old}").status_code == 200


def test_expired_idempotency_keys_are_free_again_and_purged(api):
    resources = api.app.state.resources
    keys = IdempotencyRepository(resources.database)

    assert _run(api, keys.reserve, "k-1", "fp-a", timedelta(hours=1)) is None

    async def _expire() -> None:
        async with resources.database.engine.begin() as connection:
            await connection.execute(update(idempotency_keys).values(expires_at=utcnow() - timedelta(seconds=1)))

    _run(api, _expire)
    # Expired: a different request may take the key.
    assert _run(api, keys.reserve, "k-1", "fp-b", timedelta(hours=1)) is None
    _run(api, _expire)
    assert _run(api, keys.purge_expired) == 1
    assert row(api, "idempotency_keys", key="k-1") is None


def test_ids_are_time_ordered():
    first, second = new_id("doc"), new_id("doc")
    assert len(first) == len(second) == 28
    assert first[:16] <= second[:16]
