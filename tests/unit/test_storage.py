from __future__ import annotations

import pytest

from src.common.storage.base import ObjectNotFoundError, object_key
from src.common.storage.local import LocalStorage


async def test_local_storage_round_trip(tmp_path):
    storage = LocalStorage(tmp_path)
    key = object_key("t_1", "documents", "doc_1.pdf")

    await storage.put(key, b"%PDF-1.7", content_type="application/pdf")
    assert await storage.exists(key)
    assert await storage.get(key) == b"%PDF-1.7"

    await storage.delete(key)
    assert not await storage.exists(key)
    await storage.delete(key)  # deleting a missing key is not an error


async def test_missing_object_raises_not_found(tmp_path):
    with pytest.raises(ObjectNotFoundError):
        await LocalStorage(tmp_path).get(object_key("t_1", "nope"))


def test_object_key_is_tenant_scoped():
    assert object_key("t_1", "documents", "a.pdf") == "tenants/t_1/documents/a.pdf"


@pytest.mark.parametrize(
    "tenant, parts",
    [("..", ("x",)), ("t_1", ("..", "t_2")), ("t_1", ("a/b",)), ("t_1", ("",)), ("t_1", ())],
)
def test_object_key_rejects_unsafe_segments(tenant, parts):
    with pytest.raises(ValueError):
        object_key(tenant, *parts)


async def test_local_storage_refuses_keys_outside_root(tmp_path):
    with pytest.raises(ValueError):
        await LocalStorage(tmp_path / "root").put("../escape.txt", b"x")
