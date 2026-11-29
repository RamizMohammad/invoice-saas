"""
Extraction lifecycle for any document type.

API side   request(): move the document to queued and enqueue one job.
           Idempotent: while a job is queued or running, asking again returns
           that job instead of starting another.
Worker     run(): queued -> processing, read the file, run the type's
           extractor, store the extraction record, then
           processing -> extracted (SUCCESS / PARTIAL_SUCCESS) or failed (ERROR).
           A document error is a stored result, not an exception; only
           infrastructure failures (database, storage) raise, so arq retries them.
Read side  latest(): the latest successful extraction of a document.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from src.common.context.request_context import RequestContext
from src.common.db.repository import Document, utcnow
from src.common.errors.exceptions import ConflictError, NotFoundError, ServiceUnavailableError
from src.common.queue.redis_queue import JobQueue
from src.common.storage.base import ObjectNotFoundError, StorageBackend
from src.documents.models.document import DocumentStatus
from src.documents.repositories.document_repository import DocumentRepository
from src.extraction.engines.base import EngineRequest
from src.extraction.models.outcome import ExtractionOutcome, ExtractionStatus
from src.extraction.registry import Extractor, get_result_schema
from src.extraction.repositories.extraction_repository import ExtractionRepository
from src.extraction.services.corrections import CorrectionRequest, apply_corrections
from src.extraction.services.export import MEDIA_TYPES, Exporter, ExportFormat, export_filename

logger = logging.getLogger(__name__)

EXTRACT_TASK = "extract_document"


class ExtractionService:
    def __init__(
        self,
        *,
        documents: DocumentRepository,
        extractions: ExtractionRepository,
        storage: StorageBackend,
        queue: JobQueue,
        extractor_for: Callable[[str], Extractor],
        engines_configured: Callable[[str], bool] | None = None,
    ) -> None:
        self._documents = documents
        self._extractions = extractions
        self._storage = storage
        self._queue = queue
        self._extractor_for = extractor_for
        # The API only needs to know an engine exists; building the extractor there would load
        # OpenCV, the Gemini SDK and a Vertex client into a process that never extracts.
        self._engines_configured = engines_configured or (lambda doc_type: bool(extractor_for(doc_type).engine_names))

    # ------------------------------------------------------------------
    # API side
    # ------------------------------------------------------------------

    async def request(self, document: Document) -> tuple[Document, str, bool]:
        """Queue an extraction of `document`. Returns (document, job_id, already_queued)."""
        doc_type, document_id = document["doc_type"], document["id"]
        RequestContext.set_function_type(f"{doc_type.upper()}-EXTRACT")
        if not self._engines_configured(doc_type):
            raise ServiceUnavailableError("No extraction engine is configured.")

        record = await self._documents.queue_for_extraction(document_id, {})
        if record is None:
            existing = await self._documents.get(document_id)
            if existing is None:
                raise NotFoundError("Extraction not found.")
            if existing["status"] in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
                return existing, _job_id(existing), True
            raise ConflictError(f"This document cannot be extracted in status '{existing['status']}'.")

        job_id = _job_id(record)
        try:
            await self._queue.enqueue(
                EXTRACT_TASK, document_id, trace_id=RequestContext.get_request_id(), job_id=job_id
            )
        except Exception as exc:
            logger.error("Could not enqueue extraction | document=%s", document_id, exc_info=True)
            await self._documents.transition(
                document_id,
                DocumentStatus.FAILED,
                {"error": {"code": "queue_unavailable", "message": "The extraction queue is unavailable."}},
            )
            raise ServiceUnavailableError("The extraction queue is unavailable. Try again shortly.") from exc

        logger.info("Extraction queued | document=%s | job=%s", document_id, job_id)
        return record, job_id, False

    async def latest(self, document: Document) -> Document | None:
        """The latest successful extraction record, or None if there is none yet."""
        extraction_id = document.get("latest_extraction_id")
        if not extraction_id:
            return None
        return await self._extractions.get(extraction_id)

    async def _require_latest(self, document: Document) -> Document:
        record = await self.latest(document)
        if record is not None:
            return record
        status = document["status"]
        if status == DocumentStatus.FAILED and document.get("error"):
            raise ConflictError(
                f"Extraction failed: {document['error']['message']}",
                details={"status": status, "error_code": document["error"]["code"]},
            )
        raise ConflictError("This document has not been extracted yet.", details={"status": status})

    async def correct(self, document: Document, request: CorrectionRequest) -> Document:
        """Apply field corrections to the latest extraction and mark the document reviewed."""
        doc_type, document_id = document["doc_type"], document["id"]
        RequestContext.set_function_type(f"{doc_type.upper()}-REVIEW")
        record = await self._require_latest(document)
        revision = record.get("revision") or 0
        if request.revision is not None and request.revision != revision:
            raise ConflictError(
                "These fields were changed since you loaded them. Reload and try again.",
                details={"revision": revision},
            )

        result, fields, line_items, changes = apply_corrections(record, request, get_result_schema(doc_type))
        updated = await self._extractions.apply_correction(
            record["id"],
            revision=revision,
            values={"result": result, "fields": fields, "line_items": line_items},
            audit={"at": utcnow(), "changes": changes},
        )
        if updated is None:
            raise ConflictError("These fields were changed at the same time. Reload and try again.")

        if await self._documents.transition(document_id, DocumentStatus.REVIEWED) is None:
            # e.g. a re-extraction was queued meanwhile; the correction still stands on this extraction.
            logger.info("Correction saved, document not moved to reviewed | document=%s", document_id)
        logger.info("Fields corrected | document=%s | changes=%d", document_id, len(changes))
        return updated

    async def export(self, document: Document, fmt: ExportFormat) -> tuple[bytes, str, str]:
        """Returns (content, media type, filename) for the latest extraction."""
        RequestContext.set_function_type(f"{document['doc_type'].upper()}-EXPORT")
        record = await self._require_latest(document)
        content = Exporter(document, record, get_result_schema(document["doc_type"])).render(fmt)
        return content, MEDIA_TYPES[fmt], export_filename(document["filename"], fmt)

    # ------------------------------------------------------------------
    # Worker side
    # ------------------------------------------------------------------

    async def run(self, document_id: str) -> str | None:
        """Process one queued document. Returns the extraction status, or None if skipped."""
        document = await self._documents.transition(document_id, DocumentStatus.PROCESSING)
        if document is None:
            logger.info("Extraction skipped: document gone or not queued | document=%s", document_id)
            return None

        doc_type = document["doc_type"]
        RequestContext.set_function_type(f"{doc_type.upper()}-EXTRACT")
        started_at = utcnow()
        try:
            file_bytes = await self._storage.get(document["storage_key"])
        except ObjectNotFoundError:
            logger.error("Source file missing | document=%s | key=%s", document_id, document["storage_key"])
            await self._documents.transition(
                document_id,
                DocumentStatus.FAILED,
                {"error": {"code": "source_missing", "message": "The uploaded file is no longer available."}},
            )
            return ExtractionStatus.ERROR

        logger.info(
            "Processing document | document=%s | mime=%s | size=%dB | pages=%d",
            document_id,
            document["content_type"],
            len(file_bytes),
            document["page_count"],
        )
        request = EngineRequest(
            document_id=document_id,
            doc_type=doc_type,
            file_bytes=file_bytes,
            mime_type=document["content_type"],
            page_count=document["page_count"],
            options=document.get("extraction_options") or {},
        )
        outcome = await self._extractor_for(doc_type).extract(request)
        del file_bytes, request

        record = await self._extractions.create(_record(document, outcome, started_at))

        if outcome.status is ExtractionStatus.ERROR:
            await self._documents.transition(
                document_id,
                DocumentStatus.FAILED,
                {"error": {"code": outcome.error_code or "unknown_error", "message": outcome.error_message or ""}},
            )
        else:
            await self._documents.transition(
                document_id, DocumentStatus.EXTRACTED, {"latest_extraction_id": record["id"]}
            )

        logger.info(
            "Extraction finished | document=%s | extraction=%s | status=%s | engine=%s | error_code=%s",
            document_id,
            record["id"],
            outcome.status,
            outcome.engine,
            outcome.error_code,
        )
        return outcome.status

    async def delete_for_document(self, document_id: str) -> None:
        removed = await self._extractions.delete_for_document(document_id)
        logger.debug("Extractions removed | document=%s | count=%d", document_id, removed)


def _job_id(document: Document) -> str:
    return f"extract-{document['id']}-{document.get('extraction_attempts', 1)}"


def _record(document: Document, outcome: ExtractionOutcome, started_at: Any) -> dict[str, Any]:
    usage = outcome.usage
    return {
        "document_id": document["id"],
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
