from __future__ import annotations

from src.config import StorageBackendKind, StorageSettings
from src.db.database import Database
from src.storage.base import StorageBackend


def build_storage(settings: StorageSettings, database: Database | None = None) -> StorageBackend:
    if settings.backend is StorageBackendKind.PIXELVAULT:
        from src.storage.pixelvault import PixelVaultStorage

        if database is None:
            raise ValueError("The pixelvault backend keeps its key map in the database; pass the Database")
        return PixelVaultStorage(settings, database)

    from src.storage.local import LocalStorage

    return LocalStorage(settings.local_root)
