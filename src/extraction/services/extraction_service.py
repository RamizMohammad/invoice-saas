"""
Extraction lifecycle for any document type.

API side   request(): move the document to queued and enqueue one job.
           Idempotent: while a job is queued or running, asking again returns
           that job instead of starting another.
Worker     run(): queued -> processing, read the file, run the type's
           extractor, store the extraction record and a usage event, then
           processing -> extracted (SUCCESS / PARTIAL_SUCCESS) or failed (ERROR).
           A document error is a stored result, not an exception; only
           infrastructure failures (Mongo, storage) raise, so arq retries them.
Read side  fields(): the latest successful extraction of a document.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from src.common.auth.principal import Principal
from src.common.context.request_context import RequestContext
from src.common.db.repository import Document, utcnow
from src.common.errors.exceptions import ConflictError, NotFoundError, ServiceUnavailableError
from src.common.observability import metrics
from src.common.queue.redis_queue import JobQueue
from src.common.storage.base import ObjectNotFoundError, StorageBackend
from src.documents.models.document import DocumentStatus
from src.documents.repositories.document_repository import DocumentRepository
from src.extraction.engines.base import EngineRequest
from src.extraction.models.outcome import ExtractionOutcome, ExtractionStatus
from src.extraction.registry import Extractor, get_result_schema
from src.extraction.repositories.extraction_repository import ExtractionRepository, UsageRepository
from src.extraction.services.corrections import CorrectionRequest, apply_corrections
from src.extraction.services.export import MEDIA_TYPES, Exporter, ExportFormat, export_filename
from src.templates.services.template_service import TemplateService

logger = logging.getLogger(__name__)

EXTRACT_TASK = "extract_document"

# Called once a run has finished, with the document in its final status and
# the extraction record (webhooks). A failure here never fails the run.
FinishedNotifier = Callable[[str, Document, Document], Awaitable[None]]
# (tenant_id, doc_type, document_id): raises when the plan has no room for the document (billing).
QuotaCheck = Callable[[str, str, str], Awaitable[None]]


def _label(doc_type: str) -> str:
    return doc_type.replace("_", " ").capitalize()


class ExtractionService:
    def __init__(
        self,
        *,
        documents: DocumentRepository,
        extractions: ExtractionRepository,
        usage: UsageRepository,
        storage: StorageBackend,
        queue: JobQueue,
        templates: TemplateService,
        extractor_for: Callable[[str], Extractor],
        notify_finished: FinishedNotifier | None = None,
        check_quota: QuotaCheck | None = None,
    ) -> None:
        self._documents = documents
        self._extractions = extractions
        self._usage = usage
        self._storage = storage
        self._queue = queue
        self._templates = templates
        self._extractor_for = extractor_for
        self._notify_finished = notify_finished
        self._check_quota = check_quota

    # ------------------------------------------------------------------
    # API side
    # ------------------------------------------------------------------

    async def request(
        self, principal: Principal, doc_type: str, document_id: str, template_id: str | None = None
    ) -> tuple[Document, str, bool]:
        """Returns (document, job_id, already_queued). Applies the named or default template."""
        RequestContext.set_function_type(f"{doc_type.upper()}-EXTRACT")
        if not self._extractor_for(doc_type).engine_names:
            raise ServiceUnavailableError("No extraction engine is configured.")

        tenant_id = principal.tenant_id
        if self._check_quota is not None:
            await self._check_quota(tenant_id, doc_type, document_id)
        used_template, template = await self._templates.resolve(tenant_id, doc_type, template_id)
        # Engine options are a snapshot: editing the template later does not change a queued run.
        options = {"template_id": used_template, "excluded_pans": template.excluded_pans}
        record = await self._documents.queue_for_extraction(tenant_id, doc_type, document_id, options)
        if record is None:
            existing = await self._documents.get(tenant_id, doc_type, document_id)
            if existing is None:
                raise NotFoundError(f"{_label(doc_type)} not found.")
            if existing["status"] in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
                return existing, _job_id(existing), True
            raise ConflictError(f"{_label(doc_type)} cannot be extracted in status '{existing['status']}'.")

        job_id = _job_id(record)
        try:
            await self._queue.enqueue(
                EXTRACT_TASK, tenant_id, document_id, trace_id=RequestContext.get_request_id(), job_id=job_id
            )
        except Exception as exc:
            logger.error("Could not enqueue extraction | document=%s", document_id, exc_info=True)
            await self._documents.transition(
                tenant_id,
                document_id,
                DocumentStatus.FAILED,
                {"error": {"code": "queue_unavailable", "message": "The extraction queue is unavailable."}},
            )
            raise ServiceUnavailableError("The extraction queue is unavailable. Try again shortly.") from exc

        logger.info("Extraction queued | document=%s | job=%s", document_id, job_id)
        return record, job_id, False

    async def fields(self, principal: Principal, doc_type: str, document_id: str) -> Document:
        document = await self._documents.get(principal.tenant_id, doc_type, document_id)
        if document is None:
            raise NotFoundError(f"{_label(doc_type)} not found.")
        extraction_id = document.get("latest_extraction_id")
        if not extraction_id:
            status = document["status"]
            if status == DocumentStatus.FAILED and document.get("error"):
                raise ConflictError(
                    f"Extraction failed: {document['error']['message']}",
                    details={"status": status, "error_code": document["error"]["code"]},
                )
            raise ConflictError(
                "This document has not been extracted yet. Start an extraction first.", details={"status": status}
            )
        record = await self._extractions.get(principal.tenant_id, extraction_id)
        if record is None:  # the record was deleted underneath the pointer
            raise NotFoundError("Extraction not found.")
        return record

    async def correct(
        self, principal: Principal, doc_type: str, document_id: str, request: CorrectionRequest
    ) -> Document:
        """Apply field corrections to the latest extraction and mark the document reviewed."""
        RequestContext.set_function_type(f"{doc_type.upper()}-REVIEW")
        record = await self.fields(principal, doc_type, document_id)
        revision = record.get("revision") or 0
        if request.revision is not None and request.revision != revision:
            raise ConflictError(
                "These fields were changed since you loaded them. Reload and try again.",
                details={"revision": revision},
            )

        result, fields, line_items, changes = apply_corrections(record, request, get_result_schema(doc_type))
        audit = {"at": utcnow(), "by": principal.user_id or principal.api_key_id, "changes": changes}
        updated = await self._extractions.apply_correction(
            principal.tenant_id,
            record["_id"],
            revision=revision,
            values={"result": result, "fields": fields, "line_items": line_items},
            audit=audit,
        )
        if updated is None:
            raise ConflictError("These fields were changed at the same time. Reload and try again.")

        document = await self._documents.transition(principal.tenant_id, document_id, DocumentStatus.REVIEWED)
        if document is None:
            # e.g. a re-extraction was queued meanwhile; the correction still stands on this extraction.
            logger.info("Correction saved, document not moved to reviewed | document=%s", document_id)
        logger.info("Fields corrected | document=%s | changes=%d", document_id, len(changes))
        return updated

    async def export(
        self, principal: Principal, doc_type: str, document_id: str, fmt: ExportFormat
    ) -> tuple[bytes, str, str]:
        """Returns (content, media type, filename) for the latest extraction."""
        RequestContext.set_function_type(f"{doc_type.upper()}-EXPORT")
        record = await self.fields(principal, doc_type, document_id)
        document = await self._documents.get(principal.tenant_id, doc_type, document_id)
        if document is None:
            raise NotFoundError(f"{_label(doc_type)} not found.")
        template_id = (record.get("options") or {}).get("template_id")
        try:
            _, template = await self._templates.resolve(principal.tenant_id, doc_type, template_id)
        except NotFoundError:  # the template was deleted since; fall back to the current default
            _, template = await self._templates.resolve(principal.tenant_id, doc_type, None)
        content = Exporter(document, record, template, get_result_schema(doc_type)).render(fmt)
        return content, MEDIA_TYPES[fmt], export_filename(document["filename"], fmt)

    # ------------------------------------------------------------------
    # Worker side
    # ------------------------------------------------------------------

    async def run(self, tenant_id: str, document_id: str) -> str | None:
        """Process one queued document. Returns the extraction status, or None if skipped."""
        RequestContext.set_tenant_id(tenant_id)
        document = await self._documents.transition(tenant_id, document_id, DocumentStatus.PROCESSING)
        if document is None:
            logger.info("Extraction skipped: document gone or not queued | document=%s", document_id)
            return None

        doc_type = document["doc_type"]
        RequestContext.set_function_type(f"{doc_type.upper()}-EXTRACT")
        started_at = utcnow()
        started = time.perf_counter()
        try:
            file_bytes = await self._storage.get(document["storage_key"])
        except ObjectNotFoundError:
            logger.error("Source file missing | document=%s | key=%s", document_id, document["storage_key"])
            final = await self._documents.transition(
                tenant_id,
                document_id,
                DocumentStatus.FAILED,
                {"error": {"code": "source_missing", "message": "The uploaded file is no longer available."}},
            )
            await self._notify(tenant_id, final, {})
            return ExtractionStatus.ERROR

        logger.info(
            "Processing document | document=%s | mime=%s | size=%dB | pages=%d",
            document_id,
            document["content_type"],
            len(file_bytes),
            document["page_count"],
        )
        request = EngineRequest(
            tenant_id=tenant_id,
            document_id=document_id,
            doc_type=doc_type,
            file_bytes=file_bytes,
            mime_type=document["content_type"],
            page_count=document["page_count"],
            options=document.get("extraction_options") or {},
        )
        outcome = await self._extractor_for(doc_type).extract(request)
        del file_bytes, request

        record = await self._extractions.create(tenant_id, _record(document, outcome, started_at))
        await self._record_usage(tenant_id, document, record["_id"], outcome)
        metrics.record_extraction(
            tenant_id=tenant_id,
            doc_type=doc_type,
            engine=outcome.engine,
            status=outcome.status.value,
            pages=outcome.usage.pages,
            seconds=time.perf_counter() - started,
            cost=outcome.usage.cost_usd,
            attempts=[(a.engine, a.outcome) for a in outcome.attempts],
            billable=bool(outcome.usage.calls) and outcome.status is not ExtractionStatus.ERROR,
        )

        if outcome.status is ExtractionStatus.ERROR:
            final = await self._documents.transition(
                tenant_id,
                document_id,
                DocumentStatus.FAILED,
                {"error": {"code": outcome.error_code or "unknown_error", "message": outcome.error_message or ""}},
            )
        else:
            final = await self._documents.transition(
                tenant_id, document_id, DocumentStatus.EXTRACTED, {"latest_extraction_id": record["_id"]}
            )

        logger.info(
            "Extraction finished | document=%s | extraction=%s | status=%s | engine=%s | error_code=%s",
            document_id,
            record["_id"],
            outcome.status,
            outcome.engine,
            outcome.error_code,
        )
        await self._notify(tenant_id, final, record)
        return outcome.status

    async def _notify(self, tenant_id: str, document: Document | None, record: Document) -> None:
        if document is None or self._notify_finished is None:
            return
        try:
            await self._notify_finished(tenant_id, document, record)
        except Exception:
            logger.error("Finished-notification failed | document=%s", document["_id"], exc_info=True)

    async def _record_usage(
        self, tenant_id: str, document: Document, extraction_id: str, outcome: ExtractionOutcome
    ) -> None:
        usage = outcome.usage
        if not usage.calls:
            return  # nothing was sent to an engine, nothing to count
        await self._usage.record(
            tenant_id,
            {
                "document_id": document["_id"],
                "extraction_id": extraction_id,
                "doc_type": document["doc_type"],
                "pages": usage.pages,
                "engine": usage.engine,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cached_tokens": usage.cached_tokens,
                "cost_usd": usage.cost_usd,
                # Billing rule (open decision): a page counts when the run produced data.
                "billable": outcome.status is not ExtractionStatus.ERROR,
            },
        )

    async def delete_for_document(self, tenant_id: str, document_id: str) -> None:
        removed = await self._extractions.delete_for_document(tenant_id, document_id)
        logger.debug("Extractions removed | document=%s | count=%d", document_id, removed)


def _job_id(document: Document) -> str:
    return f"extract-{document['_id']}-{document.get('extraction_attempts', 1)}"


def _record(document: Document, outcome: ExtractionOutcome, started_at: Any) -> dict[str, Any]:
    usage = outcome.usage
    return {
        "document_id": document["_id"],
        "doc_type": document["doc_type"],
        "attempt": document.get("extraction_attempts", 1),
        "options": document.get("extraction_options") or {},
        "status": outcome.status.value,
        "message": outcome.message,
        "engine": outcome.engine,
        "model_version": outcome.model_version,
        "engine_attempts": [attempt.to_dict() for attempt in outcome.attempts],
        "result": outcome.result,
        "fields": {path: value.model_dump(mode="json") for path, value in outcome.fields.items()},
        "line_items": [{k: v.model_dump(mode="json") for k, v in row.items()} for row in outcome.line_items],
        "warnings": [warning.to_dict() for warning in outcome.warnings],
        "error": (
            {"code": outcome.error_code, "message": outcome.error_message, "detail": outcome.error_detail}
            if outcome.status is ExtractionStatus.ERROR
            else None
        ),
        "usage": {
            "pages": usage.pages,
            "calls": usage.calls,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cached_tokens": usage.cached_tokens,
            "cost_usd": usage.cost_usd,
        },
        "request_id": RequestContext.get_request_id(),
        "trace_id": RequestContext.get_trace_id(),
        "started_at": started_at,
        "finished_at": utcnow(),
    }
