"""Every module's MongoDB indexes, created by the API at startup."""

from __future__ import annotations

from pymongo import IndexModel

from src.api.idempotency import IDEMPOTENCY_INDEXES
from src.documents.repositories.document_repository import DOCUMENT_INDEXES
from src.extraction.repositories.extraction_repository import EXTRACTION_INDEXES

ALL_INDEXES: dict[str, list[IndexModel]] = {
    **DOCUMENT_INDEXES,
    **EXTRACTION_INDEXES,
    **IDEMPOTENCY_INDEXES,
}
