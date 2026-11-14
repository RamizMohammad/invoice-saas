"""
Object storage interface.

Documents and page images are stored under tenant-scoped keys built by
`object_key()`, so one tenant's objects can never be addressed with another
tenant's id. Retention (how long objects are kept) is a policy decision that
is still open; it will plug in on top of `delete()`.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._\-]+$")


class ObjectNotFoundError(LookupError):
    """Raised when a key does not exist in storage."""


def object_key(tenant_id: str, *parts: str) -> str:
    """
    Build a storage key: `tenants/<tenant_id>/<part>/<part>...`.

    Every segment is validated, so a crafted id such as "../other" cannot
    escape the tenant's prefix.
    """
    segments = (tenant_id, *parts)
    if not parts:
        raise ValueError("object_key needs at least one part after the tenant id")
    for segment in segments:
        if not segment or segment in {".", ".."} or not _SAFE_SEGMENT.match(segment):
            raise ValueError(f"Unsafe storage key segment: {segment!r}")
    return "/".join(("tenants", *segments))


class StorageBackend(ABC):
    @abstractmethod
    async def put(self, key: str, data: bytes, content_type: str | None = None) -> None: ...

    @abstractmethod
    async def get(self, key: str) -> bytes:
        """Return the object's bytes, or raise ObjectNotFoundError."""

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Delete the object. Deleting a missing key is not an error."""

    @abstractmethod
    async def delete_prefix(self, prefix: str) -> int:
        """Delete every object under `prefix` (must end with '/'). Returns how many."""

    @abstractmethod
    async def exists(self, key: str) -> bool: ...

    @abstractmethod
    async def ping(self) -> None:
        """Raise if the backend is unreachable."""

    async def close(self) -> None:  # noqa: B027 - optional hook
        """Release resources. Optional."""
