"""Every module's MongoDB indexes, created by the API at startup."""

from __future__ import annotations

from pymongo import IndexModel

from src.engine.documents.repositories.document_repository import DOCUMENT_INDEXES
from src.engine.extraction.repositories.extraction_repository import EXTRACTION_INDEXES
from src.platform.account.repositories.indexes import ACCOUNT_INDEXES
from src.platform.billing.service import BILLING_INDEXES
from src.platform.public_api.idempotency import IDEMPOTENCY_INDEXES

ALL_INDEXES: dict[str, list[IndexModel]] = {
    **ACCOUNT_INDEXES,
    **DOCUMENT_INDEXES,
    **EXTRACTION_INDEXES,
    **IDEMPOTENCY_INDEXES,
    **BILLING_INDEXES,
}
