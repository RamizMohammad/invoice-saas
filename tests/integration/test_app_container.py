"""The app container: accounts app, documents API and job worker in one process."""

from __future__ import annotations

import time

from pydantic import SecretStr

from src.common.config import ApiSettings, AppSettings, DatabaseSettings, Environment, Settings, StorageSettings
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import REDIS, _database_from, _database_settings, bearer, engines, signup


def test_upload_is_extracted_by_the_in_process_worker(tmp_path, extraction_template, accounts_template):
    from fastapi.testclient import TestClient

    from src.app.accounts.settings import AccountsAppSettings, AccountsDatabaseSettings, AccountsSettings
    from src.app.main import DOCUMENTS_BASE_URL, create_app

    with _database_from(extraction_template) as extraction_db, _database_from(accounts_template) as accounts_db:
        settings = Settings(
            _env_file=None,
            app=AppSettings(environment=Environment.TEST),
            database=DatabaseSettings(**_database_settings(extraction_db)),
            redis=REDIS,
            storage=StorageSettings(local_root=str(tmp_path / "storage")),
            api=ApiSettings(key=SecretStr("in-process-" + "k" * 32)),
        )
        accounts_settings = AccountsSettings(
            _env_file=None,
            app=AccountsAppSettings(environment=Environment.TEST),
            database=AccountsDatabaseSettings(**_database_settings(accounts_db)),
            redis=REDIS,
        )
        app = create_app(settings, accounts_settings, run_worker=True)
        # The accounts app reaches the documents API in memory, with its key.
        assert accounts_settings.extraction.url == DOCUMENTS_BASE_URL
        assert accounts_settings.extraction.api_key.get_secret_value() == settings.api.key.get_secret_value()

        with engines(FakeEngine("lightocr")), TestClient(app) as client:
            client.portal.call(app.state.resources.redis.flushdb)
            assert client.get("/health").json()["checks"]["extraction"]["status"] == "ok"
            owner = signup(client, "owner@sharma.example.com")
            created = client.post(
                "/api/extractions",
                headers=bearer(owner),
                data={"doc_type": "invoice"},
                files={"file": ("bill.pdf", make_pdf("Tax Invoice", "Invoice No: A-1"), "application/pdf")},
            )
            assert created.status_code == 202, created.text
            for _ in range(100):
                doc = client.get(f"/api/extractions/{created.json()['id']}", headers=bearer(owner)).json()
                if doc["status"] in ("completed", "failed"):
                    break
                time.sleep(0.1)
            assert doc["status"] == "completed", doc
            assert doc["result"]["engine"] == "lightocr"
