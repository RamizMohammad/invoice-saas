"""Builds the document and extraction services from the shared Resources (API and worker)."""

from __future__ import annotations

from src.common.resources import Resources
from src.documents.repositories.document_repository import DocumentRepository
from src.documents.services.document_service import DocumentService
from src.extraction.engines.slots import configured_engine_names
from src.extraction.registry import built_extractor, get_extractor
from src.extraction.repositories.extraction_repository import ExtractionRepository
from src.extraction.services.extraction_service import ExtractionService


def build_extraction_service(resources: Resources) -> ExtractionService:
    database = resources.database
    return ExtractionService(
        documents=DocumentRepository(database),
        extractions=ExtractionRepository(database),
        storage=resources.storage,
        queue=resources.queue,
        extractor_for=lambda doc_type: get_extractor(doc_type, resources.settings),
        engines_configured=lambda doc_type: _engines_configured(doc_type, resources),
    )


def build_document_service(resources: Resources) -> DocumentService:
    return DocumentService(
        repository=DocumentRepository(resources.database),
        storage=resources.storage,
        upload_settings=resources.settings.upload,
        # Deleting a document also removes its extraction records.
        delete_hooks=[build_extraction_service(resources).delete_for_document],
    )


def _engines_configured(doc_type: str, resources: Resources) -> bool:
    # An extractor that already exists (the worker's, or a test override) knows its engines. Otherwise
    # read the settings, so the API never builds one: that would load OpenCV and the Gemini SDK.
    extractor = built_extractor(doc_type)
    if extractor is not None:
        return bool(extractor.engine_names)
    return bool(configured_engine_names(resources.settings))
