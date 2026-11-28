from __future__ import annotations

import pytest

from src.common.storage.base import ObjectNotFoundError, object_key
from src.common.storage.local import LocalStorage


async def test_local_storage_round_trip(tmp_path):
    storage = LocalStorage(tmp_path)
    key = object_key("documents", "doc_1", "original.pdf")

    await storage.put(key, b"%PDF-1.7", content_type="application/pdf")
    assert await storage.exists(key)
    assert await storage.get(key) == b"%PDF-1.7"

    await storage.delete(key)
    assert not await storage.exists(key)
    await storage.delete(key)  # deleting a missing key is not an error


async def test_missing_object_raises_not_found(tmp_path):
    with pytest.raises(ObjectNotFoundError):
        await LocalStorage(tmp_path).get(object_key("documents", "nope"))


def test_object_key_joins_segments():
    assert object_key("documents", "doc_1", "original.pdf") == "documents/doc_1/original.pdf"


@pytest.mark.parametrize(
    "parts",
    [("..", "x"), ("documents", "..", "doc_2"), ("documents", "a/b"), ("documents", ""), ("documents",), ()],
)
def test_object_key_rejects_unsafe_segments(parts):
    with pytest.raises(ValueError):
        object_key(*parts)


async def test_local_storage_refuses_keys_outside_root(tmp_path):
    with pytest.raises(ValueError):
        await LocalStorage(tmp_path / "root").put("../escape.txt", b"x")
