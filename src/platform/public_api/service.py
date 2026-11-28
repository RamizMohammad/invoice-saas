"""
Public developer API: upload and extract in one call, then poll for the
result. Built on the same document and extraction services the
dashboard uses; only the shape of the resource differs (PublicExtraction).
"""

from __future__ import annotations

import logging

from src.common.auth.principal import Principal
from src.common.db.repository import Document
from src.common.errors.exceptions import BadRequestError, NotFoundError
from src.engine.documents.models.document import DocumentSource, DocumentStatus
from src.engine.documents.repositories.document_repository import DocumentRepository
from src.engine.documents.services.document_service import DocumentService
from src.engine.extraction.models.public import PublicExtraction
from src.engine.extraction.registry import registered_doc_types
from src.engine.extraction.repositories.extraction_repository import ExtractionRepository
from src.engine.extraction.services.extraction_service import ExtractionService

logger = logging.getLogger(__name__)

# A duplicate upload in one of these states is (re)queued; otherwise its current state is returned.
_START_FROM = (DocumentStatus.UPLOADED, DocumentStatus.FAILED)


class PublicExtractionService:
    def __init__(
        self,
        *,
        documents: DocumentService,
        document_repository: DocumentRepository,
        extractions: ExtractionService,
        extraction_repository: ExtractionRepository,
    ) -> None:
        self._documents = documents
        self._document_repository = document_repository
        self._extractions = extractions
        self._extraction_repository = extraction_repository

    @staticmethod
    def check_doc_type(doc_type: str) -> str:
        if doc_type not in registered_doc_types():
            raise BadRequestError(f"Unknown document type '{doc_type}'.", details={"supported": registered_doc_types()})
        return doc_type

    async def create(
        self, principal: Principal, doc_type: str, data: bytes, filename: str | None
    ) -> tuple[PublicExtraction, bool]:
        """Returns (resource, started). started is False for a duplicate already queued or extracted."""
        document, duplicate = await self._documents.upload_bytes(
            principal, doc_type, data, filename, source=DocumentSource.API
        )
        started = not duplicate or document["status"] in _START_FROM
        if started:
            document, _, already = await self._extractions.request(principal, doc_type, document["_id"])
            started = not already
        logger.info("Public extraction | document=%s | duplicate=%s | started=%s", document["_id"], duplicate, started)
        return await self._resource(principal, document), started

    async def get(self, principal: Principal, document_id: str) -> PublicExtraction:
        document = await self._document_repository.get_any_type(principal.tenant_id, document_id)
        if document is None:
            raise NotFoundError("Extraction not found.")
        return await self._resource(principal, document)

    async def list(
        self, principal: Principal, doc_type: str, *, limit: int, cursor: str | None, status: DocumentStatus | None
    ) -> tuple[list[PublicExtraction], str | None]:
        documents, next_cursor = await self._documents.list(
            principal, doc_type, limit=limit, cursor=cursor, status=status, created_from=None, created_to=None
        )
        return [await self._resource(principal, d) for d in documents], next_cursor

    async def _resource(self, principal: Principal, document: Document) -> PublicExtraction:
        record = None
        if document.get("latest_extraction_id"):
            record = await self._extraction_repository.get(principal.tenant_id, document["latest_extraction_id"])
        return PublicExtraction.build(document, record)
