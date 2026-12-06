"""PixelVault storage backend against real Postgres and a fake PixelVault that answers like the real one."""

from __future__ import annotations

import json
import uuid

import httpx2
import pytest

from src.app.core.storage import ObjectNotFoundError, PixelVaultError, PixelVaultStorage
from src.common.config import Settings, StorageBackendKind, StorageSettings
from src.common.crypto import Cipher, EncryptedStorage, generate_key
from tests.factories import make_pdf
from tests.fakes import FakeEngine
from tests.integration.conftest import _query, create, engines, run_worker


class FakePixelVault:
    """In-memory PixelVault: the /files routes and /health, with its response shapes."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.users: dict[str, str] = {}
        self.fail_uploads = False
        self.fail_deletes = False

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if request.method == "GET" and path == "/health":
            return httpx2.Response(200, json={"status": "ok", "total_files": len(self.files)})
        if request.method == "POST" and path == "/files":
            if self.fail_uploads:
                return httpx2.Response(500, text="Internal Server Error")
            body = request.content
            start = body.index(b"\r\n\r\n") + 4
            end = body.rindex(b"\r\n--")
            file_id = str(uuid.uuid4())
            self.files[file_id] = body[start:end]
            self.users[file_id] = request.url.params["user_id"]
            return httpx2.Response(200, json={"ok": True, "file_id": file_id, "meta_id": str(uuid.uuid4())})
        if path.startswith("/files/"):
            file_id = path.split("/")[2]
            if file_id not in self.files:
                return httpx2.Response(404, json={"detail": f"File not found: {file_id}"})
            if request.method == "GET":
                return httpx2.Response(200, content=self.files[file_id])
            if request.method == "DELETE":
                if self.fail_deletes:
                    return httpx2.Response(503, text="busy")
                del self.files[file_id]
                return httpx2.Response(200, json={"ok": True, "deleted": file_id})
        return httpx2.Response(404)


def _storage(api, vault: FakePixelVault) -> PixelVaultStorage:
    settings = StorageSettings(backend=StorageBackendKind.PIXELVAULT, pixelvault_url="http://pixelvault:8006")
    return PixelVaultStorage(settings, api.app.state.resources.database, transport=httpx2.MockTransport(vault.handler))


def _run(api, fn, *args):
    return api.portal.call(fn, *args)


def count(api, table: str) -> int:
    return _query(api, f"SELECT count(*) AS n FROM {table}", {})[0]["n"]


def test_put_get_exists_delete(api):
    vault = FakePixelVault()
    storage = _storage(api, vault)
    key = "documents/doc_1/original.pdf"

    _run(api, storage.put, key, b"%PDF-1 hello", "application/pdf")
    assert list(vault.files.values()) == [b"%PDF-1 hello"]
    assert set(vault.users.values()) == {"bear-docs"}
    assert _run(api, storage.exists, key)
    assert _run(api, storage.get, key) == b"%PDF-1 hello"
    assert count(api, "storage_objects") == 1

    _run(api, storage.delete, key)
    assert vault.files == {}
    assert not _run(api, storage.exists, key)
    assert count(api, "storage_objects") == 0
    with pytest.raises(ObjectNotFoundError):
        _run(api, storage.get, key)
    _run(api, storage.delete, key)  # deleting a missing key is not an error
    _run(api, storage.ping)


def test_overwrite_replaces_the_file_and_removes_the_old_one(api):
    vault = FakePixelVault()
    storage = _storage(api, vault)
    _run(api, storage.put, "documents/doc_1/original.pdf", b"first")
    _run(api, storage.put, "documents/doc_1/original.pdf", b"second")
    assert list(vault.files.values()) == [b"second"]
    assert _run(api, storage.get, "documents/doc_1/original.pdf") == b"second"


def test_delete_prefix_only_touches_that_document(api):
    vault = FakePixelVault()
    storage = _storage(api, vault)
    for key in ("documents/doc_1/original.pdf", "documents/doc_1/page_1.png", "documents/doc_12/original.pdf"):
        _run(api, storage.put, key, key.encode())
    assert _run(api, storage.delete_prefix, "documents/doc_1/") == 2
    assert list(vault.files.values()) == [b"documents/doc_12/original.pdf"]
    with pytest.raises(ValueError):
        _run(api, storage.delete_prefix, "documents/")


def test_a_file_missing_in_pixelvault_reads_as_not_found(api):
    vault = FakePixelVault()
    storage = _storage(api, vault)
    _run(api, storage.put, "documents/doc_1/original.pdf", b"x")
    vault.files.clear()  # removed by hand in the PixelVault admin panel
    with pytest.raises(ObjectNotFoundError):
        _run(api, storage.get, "documents/doc_1/original.pdf")
    _run(api, storage.delete, "documents/doc_1/original.pdf")  # PixelVault's 404 counts as deleted
    assert count(api, "storage_objects") == 0


def test_failures_surface_and_keep_the_mapping_for_a_retry(api):
    vault = FakePixelVault()
    storage = _storage(api, vault)
    vault.fail_uploads = True
    with pytest.raises(PixelVaultError):
        _run(api, storage.put, "documents/doc_1/original.pdf", b"x")
    assert count(api, "storage_objects") == 0

    vault.fail_uploads = False
    _run(api, storage.put, "documents/doc_1/original.pdf", b"x")
    vault.fail_deletes = True
    with pytest.raises(PixelVaultError):
        _run(api, storage.delete, "documents/doc_1/original.pdf")
    assert count(api, "storage_objects") == 1  # still mapped, so the delete can run again


def test_upload_extract_and_delete_through_the_api(api):
    vault = FakePixelVault()
    cipher = Cipher({"k1": generate_key()}, "k1")
    api.app.state.resources.storage = EncryptedStorage(_storage(api, vault), cipher)
    pdf = make_pdf("Invoice No: PV-1")

    with engines(FakeEngine("gemini")):
        extraction = create(api, pdf).json()
        assert len(vault.files) == 1
        stored = next(iter(vault.files.values()))
        assert pdf not in stored and b"PV-1" not in stored  # PixelVault only ever sees ciphertext
        assert run_worker(api, extraction["id"]) == "SUCCESS"

    result = api.get(f"/v1/extractions/{extraction['id']}")
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "completed"  # the worker read the file back from PixelVault

    assert api.delete(f"/v1/extractions/{extraction['id']}").status_code == 204
    assert vault.files == {}
    assert count(api, "storage_objects") == 0


def test_unreachable_pixelvault_is_reported_as_storage_not_extraction(api):
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("All connection attempts failed", request=request)

    settings = StorageSettings(backend=StorageBackendKind.PIXELVAULT, pixelvault_url="http://pixelvault:8006")
    database = api.app.state.resources.database
    api.app.state.resources.storage = PixelVaultStorage(settings, database, transport=httpx2.MockTransport(refuse))

    response = create(api, make_pdf("Invoice No: PV-2"))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "storage_unavailable"
    assert "storage" in response.json()["error"]["message"]

    health = api.get("/health")
    assert health.status_code == 503 and health.json()["checks"]["storage"]["status"] == "down"


def test_a_proxy_body_limit_is_named_in_the_error(api):
    def nginx_413(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(413, text="<html><center>nginx</center></html>")

    settings = StorageSettings(backend=StorageBackendKind.PIXELVAULT, pixelvault_url="https://vault.example.in")
    storage = PixelVaultStorage(settings, api.app.state.resources.database, transport=httpx2.MockTransport(nginx_413))
    with pytest.raises(PixelVaultError) as refused:
        _run(api, storage.put, "documents/doc_1/original.pdf", b"x" * 2_000_000)
    assert "client_max_body_size" in str(refused.value) and "2000000 bytes" in str(refused.value)


def test_settings_require_a_url_and_encryption_outside_development():
    with pytest.raises(ValueError, match="PIXELVAULT_URL"):
        Settings(_env_file=None, storage={"backend": "pixelvault"})
    with pytest.raises(ValueError, match="ENCRYPTION_KEYS"):
        Settings(
            _env_file=None,
            app={"environment": "production"},
            api={"key": "x" * 40},
            storage={"backend": "pixelvault", "pixelvault_url": "http://pixelvault:8006"},
        )
    production = Settings(
        _env_file=None,
        app={"environment": "production"},
        api={"key": "x" * 40},
        storage={"backend": "pixelvault", "pixelvault_url": "http://pixelvault:8006"},
        security={"encryption_keys": json.loads(json.dumps({"k1": generate_key()})), "active_key_id": "k1"},
    )
    assert production.storage.backend is StorageBackendKind.PIXELVAULT
