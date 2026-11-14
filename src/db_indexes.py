"""Every module's MongoDB indexes, created by the API at startup."""

from __future__ import annotations

from pymongo import IndexModel

from src.account.repositories.indexes import ACCOUNT_INDEXES
from src.billing.service import BILLING_INDEXES
from src.documents.repositories.document_repository import DOCUMENT_INDEXES
from src.extraction.repositories.extraction_repository import EXTRACTION_INDEXES
from src.public_api.idempotency import IDEMPOTENCY_INDEXES
from src.templates.repositories.template_repository import TEMPLATE_INDEXES
from src.webhooks.repositories import WEBHOOK_INDEXES

ALL_INDEXES: dict[str, list[IndexModel]] = {
    **ACCOUNT_INDEXES,
    **DOCUMENT_INDEXES,
    **EXTRACTION_INDEXES,
    **TEMPLATE_INDEXES,
    **WEBHOOK_INDEXES,
    **IDEMPOTENCY_INDEXES,
    **BILLING_INDEXES,
}
