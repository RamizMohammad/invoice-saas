"""
Extraction routes shared by every document type, added to the type's router:

    POST  /{id}/extract   202, queue an extraction (idempotent while one is pending)
    GET   /{id}/fields    the latest extraction: fields with confidence, line items
    PATCH /{id}/fields    correct fields; keeps the engine's value, audit trail, status reviewed
    GET   /{id}/export    ?format=json|csv|xlsx

The extractions collection is cleaned up through the documents module's
delete hook, registered once below.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Response, status

from src.account.dependencies import CurrentUser, ResourcesDep
from src.common.resources import Resources
from src.documents.api.router_factory import build_document_router, register_delete_hook
from src.documents.models.document import DocumentStatus
from src.documents.repositories.document_repository import DocumentRepository
from src.documents.services.upload_validation import _LABELS as FORMAT_LABELS
from src.extraction.models.public import PublicExtraction
from src.extraction.models.response_models import ExtractAcceptedResponse, ExtractionFieldsResponse, ExtractRequest
from src.extraction.registry import DocumentTypeSpec, get_extractor
from src.extraction.repositories.extraction_repository import ExtractionRepository, UsageRepository
from src.extraction.services.corrections import CorrectionRequest
from src.extraction.services.export import MEDIA_TYPES, ExportFormat
from src.extraction.services.extraction_service import ExtractionService
from src.templates.repositories.template_repository import TemplateRepository
from src.templates.services.template_service import TemplateService
from src.webhooks.models import WebhookEvent


def build_finished_notifier(resources: Resources):  # type: ignore[no-untyped-def]
    """Webhook events for a finished run: extraction.completed or extraction.failed."""
    from src.webhooks.api.routes import build_webhook_service

    webhooks = build_webhook_service(resources)

    async def notify(tenant_id: str, document: dict, record: dict) -> None:
        failed = document["status"] == DocumentStatus.FAILED
        event = WebhookEvent.EXTRACTION_FAILED if failed else WebhookEvent.EXTRACTION_COMPLETED
        payload = PublicExtraction.build(document, None if failed else record)
        await webhooks.emit(tenant_id, event, {"extraction": payload.model_dump(mode="json")})

    return notify


def build_extraction_service(resources: Resources) -> ExtractionService:
    database = resources.mongo.database
    return ExtractionService(
        documents=DocumentRepository(database),
        extractions=ExtractionRepository(database),
        usage=UsageRepository(database),
        storage=resources.storage,
        queue=resources.queue,
        templates=TemplateService(TemplateRepository(database)),
        extractor_for=lambda doc_type: get_extractor(doc_type, resources.settings),
        notify_finished=build_finished_notifier(resources),
        check_quota=_quota_check(resources),
    )


def _quota_check(resources: Resources):  # type: ignore[no-untyped-def]
    from src.billing.api.routes import build_billing_service

    return build_billing_service(resources).ensure_quota


def get_extraction_service(resources: ResourcesDep) -> ExtractionService:
    return build_extraction_service(resources)


ExtractionServiceDep = Annotated[ExtractionService, Depends(get_extraction_service)]


def _delete_hook_factory(resources: Resources):  # type: ignore[no-untyped-def]
    return build_extraction_service(resources).delete_for_document


register_delete_hook(_delete_hook_factory)


def build_type_router(spec: DocumentTypeSpec) -> APIRouter:
    """All routes of one document type, mounted at /api/<slug>."""
    formats = ", ".join(FORMAT_LABELS.get(mime, mime) for mime in spec.mime_types)
    router = build_document_router(spec.name, spec.label, formats)
    add_extraction_routes(router, spec.name, spec.label)
    if spec.extra_routes is not None:
        spec.extra_routes(router)
    return router


def add_extraction_routes(router: APIRouter, doc_type: str, label: str | None = None) -> None:
    label = (label or doc_type.replace("_", " ")).lower()

    @router.post(
        "/{document_id}/extract",
        response_model=ExtractAcceptedResponse,
        status_code=status.HTTP_202_ACCEPTED,
        summary=f"Start extracting a {label}",
    )
    async def extract(
        document_id: str,
        principal: CurrentUser,
        service: ExtractionServiceDep,
        body: Annotated[ExtractRequest | None, Body()] = None,
    ) -> ExtractAcceptedResponse:
        template_id = body.template_id if body else None
        record, job_id, already = await service.request(principal, doc_type, document_id, template_id)
        return ExtractAcceptedResponse(
            document_id=record["_id"], status=record["status"], job_id=job_id, already_queued=already
        )

    @router.get(
        "/{document_id}/fields",
        response_model=ExtractionFieldsResponse,
        summary=f"Extracted fields of a {label}, with confidence",
    )
    async def get_fields(
        document_id: str, principal: CurrentUser, service: ExtractionServiceDep
    ) -> ExtractionFieldsResponse:
        return ExtractionFieldsResponse.from_record(await service.fields(principal, doc_type, document_id))

    @router.patch(
        "/{document_id}/fields",
        response_model=ExtractionFieldsResponse,
        summary=f"Correct extracted fields of a {label}",
    )
    async def correct_fields(
        document_id: str, body: CorrectionRequest, principal: CurrentUser, service: ExtractionServiceDep
    ) -> ExtractionFieldsResponse:
        return ExtractionFieldsResponse.from_record(await service.correct(principal, doc_type, document_id, body))

    @router.get(
        "/{document_id}/export",
        summary=f"Export the extracted {label}",
        response_class=Response,
        responses={200: {"content": {media: {} for media in MEDIA_TYPES.values()}}},
    )
    async def export(
        document_id: str,
        principal: CurrentUser,
        service: ExtractionServiceDep,
        export_format: Annotated[ExportFormat, Query(alias="format")] = ExportFormat.JSON,
    ) -> Response:
        content, media_type, filename = await service.export(principal, doc_type, document_id, export_format)
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
