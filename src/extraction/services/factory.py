"""Builds the document and extraction services from the shared Resources (API and worker)."""

from __future__ import annotations

from src.common.resources import Resources
from src.documents.repositories.document_repository import DocumentRepository
from src.documents.services.document_service import DocumentService
from src.extraction.registry import get_extractor
from src.extraction.repositories.extraction_repository import ExtractionRepository
from src.extraction.services.extraction_service import ExtractionService


def build_extraction_service(resources: Resources) -> ExtractionService:
    database = resources.mongo.database
    return ExtractionService(
        documents=DocumentRepository(database),
        extractions=ExtractionRepository(database),
        storage=resources.storage,
        queue=resources.queue,
        extractor_for=lambda doc_type: get_extractor(doc_type, resources.settings),
    )


def build_document_service(resources: Resources) -> DocumentService:
    return DocumentService(
        repository=DocumentRepository(resources.mongo.database),
        storage=resources.storage,
        upload_settings=resources.settings.upload,
        # Deleting a document also removes its extraction records.
        delete_hooks=[build_extraction_service(resources).delete_for_document],
    )
