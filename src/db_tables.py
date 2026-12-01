"""Every table of the extraction service, for migrations (migrations/extraction)."""

from __future__ import annotations

from src.db.metadata import metadata
from src.documents.repositories import document_repository
from src.extraction.repositories import extraction_repository
from src.storage import pixelvault

# Imported for their side effect: each module adds its tables to `metadata`.
TABLE_MODULES = (document_repository, extraction_repository, pixelvault)

__all__ = ["metadata"]
