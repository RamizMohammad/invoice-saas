"""Every table of the extraction service, for migrations (migrations/extraction)."""

from __future__ import annotations

import src.api.idempotency
import src.common.storage.pixelvault
import src.documents.repositories.document_repository
import src.extraction.repositories.extraction_repository  # noqa: F401
from src.common.db.metadata import metadata

__all__ = ["metadata"]
