from __future__ import annotations

from src.common.config.settings import StorageBackendKind, StorageSettings
from src.common.db.database import Database
from src.common.storage.base import StorageBackend


def build_storage(settings: StorageSettings, database: Database | None = None) -> StorageBackend:
    if settings.backend is StorageBackendKind.PIXELVAULT:
        from src.common.storage.pixelvault import PixelVaultStorage

        if database is None:
            raise ValueError("The pixelvault backend keeps its key map in the database; pass the Database")
        return PixelVaultStorage(settings, database)

    if settings.backend is StorageBackendKind.S3:
        from src.common.storage.s3 import S3Storage

        return S3Storage(settings)

    from src.common.storage.local import LocalStorage

    return LocalStorage(settings.local_root)
