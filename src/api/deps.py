"""
FastAPI dependencies shared by the routes.

    require_api_key  `X-API-Key` must match API__KEY. With no key configured
                     (local development) every call is let through; staging
                     and production refuse to start without one.

When users or tenants are added later, this is the one place that changes:
the key check becomes a "who is calling" check.
"""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends
from fastapi.security import APIKeyHeader

from src.common.errors.exceptions import UnauthorizedError
from src.common.resources import Resources, get_resources
from src.documents.services.document_service import DocumentService
from src.extraction.services.extraction_service import ExtractionService
from src.extraction.services.factory import build_document_service, build_extraction_service

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

ResourcesDep = Annotated[Resources, Depends(get_resources)]


async def require_api_key(resources: ResourcesDep, key: Annotated[str | None, Depends(_api_key_header)] = None) -> None:
    expected = resources.settings.api.key
    if expected is None:
        return
    if not key or not hmac.compare_digest(key.encode(), expected.get_secret_value().encode()):
        raise UnauthorizedError("A valid API key is required (X-API-Key header).")


def get_document_service(resources: ResourcesDep) -> DocumentService:
    return build_document_service(resources)


def get_extraction_service(resources: ResourcesDep) -> ExtractionService:
    return build_extraction_service(resources)


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
ExtractionServiceDep = Annotated[ExtractionService, Depends(get_extraction_service)]
