from __future__ import annotations

from src.common.config.settings import StorageBackendKind, StorageSettings
from src.common.storage.base import StorageBackend


def build_storage(settings: StorageSettings) -> StorageBackend:
    if settings.backend is StorageBackendKind.S3:
        from src.common.storage.s3 import S3Storage

        return S3Storage(settings)

    from src.common.storage.local import LocalStorage

    return LocalStorage(settings.local_root)
