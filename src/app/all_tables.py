"""Every table of the extraction service, for migrations (migrations/extraction)."""

from __future__ import annotations

from src.app import document_tables, storage
from src.app.db import metadata

# Imported for their side effect: each module adds its tables to `metadata`.
TABLE_MODULES = (document_tables, storage)

__all__ = ["metadata"]
