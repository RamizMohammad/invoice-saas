"""
The extraction resource the /v1 API returns.

One resource per document, addressed by the document id:

    status    pending | queued | processing | completed | failed
    result    the latest successful extraction (fields with confidence, line
              items), present once there is one; it stays present while a
              re-extraction is queued
    error     why the last run failed, when status is failed

Field corrections (PATCH /{id}/fields): pure functions over an extraction record.

A correction changes the stored result in place, keeps what the engine said
in `original`, marks the field source "user" with confidence 1.0, and is
appended to the record's audit trail. The corrected result is re-validated
against the document type's result model, so a correction cannot store a
value of the wrong type (e.g. text in invoice_total).

Export of an extraction as JSON, CSV or XLSX (GET /{id}/export?format=...).

Every field is exported in schema order, headed by its field path. Fields
below REVIEW_THRESHOLD confidence are flagged for review.

  json  values by field path, confidence by field path, line items, and the
        list of paths below the review threshold
  csv   one row per line item with the header fields repeated (the shape most
        ERP imports take); one row when there are no line items
  xlsx  sheet "Fields" (field, value, confidence, source) and sheet
        "Line items"; values below the review threshold are highlighted

Text that a spreadsheet would run as a formula (=, +, -, @ first) is
prefixed with an apostrophe in CSV and XLSX.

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

Builds the document and extraction services from the shared Resources (API and worker).
"""

from __future__ import annotations

import copy
import csv
import io
import json
import logging
import re
from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from src.app.core.connections import Resources
from src.app.core.db import Document, utcnow
from src.app.core.queue import JobQueue
from src.app.core.storage import ObjectNotFoundError, StorageBackend
from src.app.documents.status import DocumentStatus
from src.app.documents.tables import DocumentRepository, ExtractionDB
from src.app.documents.upload import DocumentService
from src.common.context import RequestContext
from src.common.errors import BadRequestError, ConflictError, NotFoundError, ServiceUnavailableError, UnprocessableError
from src.extraction.doc_types import (
    Extractor,
    ResultSchema,
    built_extractor,
    configured_engine_names,
    get_extractor,
    get_result_schema,
)
from src.extraction.models.outcome import (
    EngineRequest,
    ExtractionOutcome,
    ExtractionStatus,
    FieldSource,
    FieldValue,
    OriginalValue,
)

# ---- public --------------------------------------------------------------------


class PublicStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


_STATUS = {
    DocumentStatus.UPLOADED: PublicStatus.PENDING,
    DocumentStatus.QUEUED: PublicStatus.QUEUED,
    DocumentStatus.PROCESSING: PublicStatus.PROCESSING,
    DocumentStatus.EXTRACTED: PublicStatus.COMPLETED,
    DocumentStatus.REVIEWED: PublicStatus.COMPLETED,
    DocumentStatus.FAILED: PublicStatus.FAILED,
}


def document_statuses(status: PublicStatus) -> list[DocumentStatus]:
    """The stored document statuses one public status stands for (completed is extracted or reviewed)."""
    return [stored for stored, public in _STATUS.items() if public is status]


class PublicFile(BaseModel):
    filename: str
    content_type: str
    size_bytes: int
    page_count: int


class PublicError(BaseModel):
    code: str
    message: str


class PublicWarning(BaseModel):
    code: str
    message: str


class PublicCheck(BaseModel):
    code: str
    passed: bool
    message: str
    fields: list[str] = Field(default_factory=list, description="The fields a failed check doubts")


class PublicResult(BaseModel):
    extraction_id: str
    status: ExtractionStatus = Field(description="SUCCESS or PARTIAL_SUCCESS (warnings say what is missing)")
    engine: str | None
    model_version: str | None
    extracted_at: datetime
    reviewed: bool = Field(description="A person corrected or confirmed the fields")
    revision: int
    warnings: list[PublicWarning]
    checks: list[PublicCheck] = Field(
        default_factory=list, description="Every cross-check run on the values (totals, GSTINs, dates), passed or not"
    )
    read_seconds: float | None = Field(default=None, description="How long the extraction took")
    edits: int = Field(default=0, description="How many corrections were saved")
    fields: dict[str, FieldValue]
    line_items: list[dict[str, FieldValue]]


class PublicExtraction(BaseModel):
    id: str = Field(description="The document id; use it to poll GET /extractions/{id}")
    object: str = "extraction"
    doc_type: str
    status: PublicStatus
    file: PublicFile
    created_at: datetime
    updated_at: datetime
    result: PublicResult | None = None
    error: PublicError | None = None

    @classmethod
    def build(cls, document: dict[str, Any], record: dict[str, Any] | None) -> PublicExtraction:
        status = _STATUS[DocumentStatus(document["status"])]
        result = None
        if record is not None and record.get("status") != ExtractionStatus.ERROR:
            result = PublicResult(
                extraction_id=record["id"],
                status=record["status"],
                engine=record.get("engine"),
                model_version=record.get("model_version"),
                extracted_at=record["finished_at"],
                reviewed=bool(record.get("corrections")) or document["status"] == DocumentStatus.REVIEWED,
                revision=record.get("revision") or 0,
                warnings=[PublicWarning(**w) for w in record.get("warnings") or []],
                checks=_checks_of(record),
                read_seconds=_seconds_between(record.get("started_at"), record.get("finished_at")),
                edits=len(record.get("corrections") or []),
                fields=record.get("fields") or {},
                line_items=record.get("line_items") or [],
            )
        error = document.get("error") if status is PublicStatus.FAILED else None
        return cls(
            id=document["id"],
            doc_type=document["doc_type"],
            status=status,
            file=PublicFile(
                filename=document["filename"],
                content_type=document["content_type"],
                size_bytes=document["size_bytes"],
                page_count=document["page_count"],
            ),
            created_at=document["created_at"],
            updated_at=document["updated_at"],
            result=result,
            error=PublicError(code=error["code"], message=error["message"]) if error else None,
        )


def _checks_of(record: dict[str, Any]) -> list[PublicCheck]:
    master = record.get("master") or {}
    return [PublicCheck(**check) for check in master.get("checks") or [] if isinstance(check, dict)]


def _seconds_between(start: Any, end: Any) -> float | None:
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        return None
    return round((end - start).total_seconds(), 1)


# ---- corrections ---------------------------------------------------------------


class LineItemChange(BaseModel):
    index: int | None = Field(default=None, ge=0, description="Row to change; omit to add a new row")
    values: dict[str, Any] = Field(default_factory=dict)
    remove: bool = False


class CorrectionRequest(BaseModel):
    fields: dict[str, Any] = Field(
        default_factory=dict, description='Field path to new value, e.g. {"invoice.invoice_number": "INV-9"}'
    )
    line_items: list[LineItemChange] = Field(default_factory=list)
    revision: int | None = Field(
        default=None, description="The revision you edited; the request is refused if the fields changed since"
    )


def _set_path(result: dict[str, Any], path: str, value: Any) -> None:
    node = result
    *parents, leaf = path.split(".")
    for key in parents:
        if not isinstance(node.get(key), dict):
            node[key] = {}  # a section the engine could not read (e.g. supplier) is created
        node = node[key]
    node[leaf] = value


def _leaves(node: Any, prefix: str = "", *, skip: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(node, dict):
        for key, child in node.items():
            if not prefix and key == skip:
                continue
            if child is None and not prefix:
                continue  # whole section missing
            path = f"{prefix}.{key}" if prefix else key
            out.update(_leaves(child, path, skip=skip) if isinstance(child, dict) else {path: child})
    return out


def _corrected(previous: FieldValue | None, value: Any) -> FieldValue:
    original = None
    if previous is not None:
        original = previous.original or OriginalValue(
            value=previous.value, confidence=previous.confidence, source=previous.source
        )
    return FieldValue(value=value, confidence=1.0, source=FieldSource.USER, original=original)


def corrected_master(master: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """
    The stored master format with a corrected result applied. The API result's sections have
    the master's paths, so the corrected sections replace the master's; derived values and the
    cross-checks are then worked out again (a corrected GSTIN gets its state, and the check
    that doubted it is re-run).
    """
    from src.extraction.master.build import derive
    from src.extraction.master.checks import run_checks
    from src.extraction.master.model import MasterInvoice

    merged = dict(master)
    for key, value in result.items():
        if key in MasterInvoice.model_fields:
            merged[key] = value
    updated = MasterInvoice.model_validate(merged)
    derive(updated)
    updated.checks = run_checks(updated)
    return updated.model_dump(mode="json")


def apply_corrections(
    record: dict[str, Any], request: CorrectionRequest, schema: ResultSchema
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Returns (result, fields, line_items, changes). Raises 400/422 on bad input."""
    if not request.fields and not request.line_items:
        raise BadRequestError("Nothing to change: send `fields` and/or `line_items`.")

    unknown = [path for path in request.fields if path not in set(schema.field_paths())]
    item_names = set(schema.line_item_fields())
    unknown += [
        f"line_items.{name}" for change in request.line_items for name in change.values if name not in item_names
    ]
    if unknown:
        raise BadRequestError("Unknown field names.", details={"unknown_fields": unknown})

    key = schema.line_items_key
    result = copy.deepcopy(record.get("result") or {})
    rows: list[dict[str, Any]] = list(result.get(key) or [])
    old_fields = {path: FieldValue(**value) for path, value in (record.get("fields") or {}).items()}
    old_cells = [{name: FieldValue(**cell) for name, cell in row.items()} for row in record.get("line_items") or []]

    changes: list[dict[str, Any]] = []
    for path, value in request.fields.items():
        _set_path(result, path, value)

    # Line items: updates and removals address current rows; additions go last.
    removed: set[int] = set()
    for change in request.line_items:
        if change.index is None:
            continue
        if change.index >= len(rows):
            raise BadRequestError(f"Line item {change.index} does not exist.", details={"line_items": len(rows)})
        if change.remove:
            removed.add(change.index)
            changes.append({"path": f"{key}.{change.index}", "old": rows[change.index], "new": None})
            continue
        rows[change.index] = {**rows[change.index], **change.values}
    additions = [change for change in request.line_items if change.index is None and not change.remove]
    keep = [i for i in range(len(rows)) if i not in removed]
    result[key] = [rows[i] for i in keep] + [dict(change.values) for change in additions]

    try:
        validated = schema.result_model.model_validate(result).model_dump(mode="json")
    except ValidationError as exc:
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        raise UnprocessableError("A corrected value has the wrong type.", details=details) from None

    # Header fields: corrected paths become user values; untouched paths keep their score.
    fields: dict[str, Any] = {}
    for path, value in _leaves(validated, skip=key).items():
        previous = old_fields.get(path)
        if path in request.fields:
            if previous is None or previous.value != value or previous.source is not FieldSource.USER:
                changes.append({"path": path, "old": previous.value if previous else None, "new": value})
            fields[path] = _corrected(previous, value)
        elif previous is not None:
            fields[path] = previous
        else:
            fields[path] = FieldValue(value=value, confidence=0.0, source=FieldSource.MODEL)

    # Line items: same rule per cell, after removals and additions.
    new_cells = [old_cells[i] if i < len(old_cells) else {} for i in keep]
    new_cells += [{} for _ in additions]
    updated = {
        change.index: change.values for change in request.line_items if change.index is not None and not change.remove
    }
    origin = keep + [None] * len(additions)
    line_items: list[dict[str, Any]] = []
    for position, row in enumerate(validated.get(key) or []):
        source_index = origin[position]
        touched = updated.get(source_index, {}) if source_index is not None else additions[position - len(keep)].values
        out_row: dict[str, Any] = {}
        for name, value in row.items():
            previous = new_cells[position].get(name)
            if name in touched:
                changes.append(
                    {"path": f"{key}.{position}.{name}", "old": previous.value if previous else None, "new": value}
                )
                out_row[name] = _corrected(previous, value)
            elif previous is not None:
                out_row[name] = previous
            else:
                out_row[name] = FieldValue(value=value, confidence=0.0, source=FieldSource.MODEL)
        line_items.append(out_row)

    return (
        validated,
        {path: fv.model_dump(mode="json") for path, fv in fields.items()},
        [{name: fv.model_dump(mode="json") for name, fv in row.items()} for row in line_items],
        changes,
    )


# ---- export --------------------------------------------------------------------


REVIEW_THRESHOLD = 0.8


class ExportFormat(StrEnum):
    JSON = "json"
    CSV = "csv"
    XLSX = "xlsx"


MEDIA_TYPES = {
    ExportFormat.JSON: "application/json",
    ExportFormat.CSV: "text/csv; charset=utf-8",
    ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def _cell(value: Any) -> Any:
    """Spreadsheet-friendly value: lists and dicts as JSON text, None as empty."""
    if value is None:
        return ""
    if isinstance(value, list | dict):
        return json.dumps(value, ensure_ascii=False)
    return _safe(value)


def export_filename(original: str, fmt: ExportFormat) -> str:
    stem = original.rsplit(".", 1)[0] if "." in original else original
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "document"
    return f"{stem[:80]}-extraction.{fmt.value}"


class Exporter:
    def __init__(self, document: dict[str, Any], record: dict[str, Any], schema: ResultSchema):
        self._document = document
        self._record = record
        self._fields: dict[str, dict[str, Any]] = record.get("fields") or {}
        self._items: list[dict[str, dict[str, Any]]] = record.get("line_items") or []
        self.header_paths = schema.field_paths()
        self.item_names = schema.line_item_fields()

    def label(self, path: str) -> str:
        return path

    def item_label(self, name: str) -> str:
        return f"line_items.{name}"

    def _field(self, path: str) -> dict[str, Any]:
        return self._fields.get(path) or {"value": None, "confidence": 0.0, "source": None}

    def _needs_review(self, cell: dict[str, Any]) -> bool:
        return cell.get("value") not in (None, "") and cell.get("confidence", 0.0) < REVIEW_THRESHOLD

    def render(self, fmt: ExportFormat) -> bytes:
        return {ExportFormat.JSON: self.json, ExportFormat.CSV: self.csv, ExportFormat.XLSX: self.xlsx}[fmt]()

    # -- json -----------------------------------------------------------------

    def json(self) -> bytes:
        fields = {path: self._field(path) for path in self.header_paths}
        items = [{name: (row.get(name) or {}).get("value") for name in self.item_names} for row in self._items]
        review = [path for path, cell in fields.items() if self._needs_review(cell)]
        review += [
            f"line_items.{i}.{name}"
            for i, row in enumerate(self._items)
            for name in self.item_names
            if self._needs_review(row.get(name) or {})
        ]
        finished = self._record.get("finished_at")
        payload = {
            "document": {
                "id": self._document["id"],
                "filename": self._document["filename"],
                "doc_type": self._document["doc_type"],
                "status": self._document["status"],
            },
            "extraction": {
                "id": self._record["id"],
                "status": self._record["status"],
                "engine": self._record.get("engine"),
                "model_version": self._record.get("model_version"),
                "extracted_at": finished.isoformat() if isinstance(finished, datetime) else finished,
                "revision": self._record.get("revision") or 0,
            },
            "fields": {path: cell["value"] for path, cell in fields.items()},
            "confidence": {path: cell["confidence"] for path, cell in fields.items()},
            "line_items": items,
            "needs_review": review,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    # -- csv ------------------------------------------------------------------

    def csv(self) -> bytes:
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([self.label(p) for p in self.header_paths] + [self.item_label(n) for n in self.item_names])
        header_values = [_cell(self._field(path)["value"]) for path in self.header_paths]
        rows = self._items or [{}]
        for row in rows:
            writer.writerow(header_values + [_cell((row.get(name) or {}).get("value")) for name in self.item_names])
        # BOM so Excel opens UTF-8 (rupee signs, Indian names) correctly.
        return ("﻿" + buffer.getvalue()).encode("utf-8")

    # -- xlsx -----------------------------------------------------------------

    def xlsx(self) -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        review_fill = PatternFill("solid", start_color="FFF4CE", end_color="FFF4CE")
        bold = Font(bold=True)

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Fields"
        sheet.append(["Field", "Label", "Value", "Confidence", "Source"])
        for path in self.header_paths:
            cell = self._field(path)
            sheet.append([path, self.label(path), _cell(cell["value"]), cell["confidence"], cell.get("source") or ""])
            if self._needs_review(cell):
                for column in range(1, 6):
                    sheet.cell(row=sheet.max_row, column=column).fill = review_fill
        for column, width in zip("ABCDE", (42, 32, 48, 12, 10), strict=True):
            sheet.column_dimensions[column].width = width

        items = workbook.create_sheet("Line items")
        items.append(["#"] + [self.item_label(name) for name in self.item_names])
        for index, row in enumerate(self._items, start=1):
            items.append([index] + [_cell((row.get(name) or {}).get("value")) for name in self.item_names])
            for offset, name in enumerate(self.item_names, start=2):
                if self._needs_review(row.get(name) or {}):
                    items.cell(row=items.max_row, column=offset).fill = review_fill

        for ws in (sheet, items):
            ws.freeze_panes = "A2"
            for header in ws[1]:
                header.font = bold

        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()


# ---- service -------------------------------------------------------------------


logger = logging.getLogger(__name__)

EXTRACT_TASK = "extract_document"


class ExtractionService:
    def __init__(
        self,
        *,
        documents: DocumentRepository,
        extractions: ExtractionDB,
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

    async def request(self, document: Document, options: dict[str, Any] | None = None) -> tuple[Document, str, bool]:
        """Queue an extraction of `document`. Returns (document, job_id, already_queued)."""
        doc_type, document_id = document["doc_type"], document["id"]
        RequestContext.set_function_type(f"{doc_type.upper()}-EXTRACT")
        if not self._engines_configured(doc_type):
            raise ServiceUnavailableError("No extraction engine is configured.")

        record = await self._documents.queue_for_extraction(document_id, options or {})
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
        values = {"result": result, "fields": fields, "line_items": line_items}
        if record.get("master") is not None:
            values["master"] = corrected_master(record["master"], result)
        updated = await self._extractions.apply_correction(
            record["id"],
            revision=revision,
            values=values,
            audit={"at": utcnow(), "changes": changes},
        )
        if updated is None:
            raise ConflictError("These fields were changed at the same time. Reload and try again.")

        if await self._documents.transition(document_id, DocumentStatus.REVIEWED) is None:
            # e.g. a re-extraction was queued meanwhile; the correction still stands on this extraction.
            logger.info("Correction saved, document not moved to reviewed | document=%s", document_id)
        logger.info("Fields corrected | document=%s | changes=%d", document_id, len(changes))
        return updated

    async def review(self, document: Document) -> None:
        """A person checked the values and found them right: mark the document reviewed without changing them."""
        RequestContext.set_function_type(f"{document['doc_type'].upper()}-REVIEW")
        await self._require_latest(document)
        if document["status"] == DocumentStatus.REVIEWED:
            return
        if await self._documents.transition(document["id"], DocumentStatus.REVIEWED) is None:
            raise ConflictError("This document is being extracted again. Reload and try once it is done.")
        logger.info("Document marked reviewed | document=%s", document["id"])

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
        "master": outcome.master,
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


# ---- setup ---------------------------------------------------------------------


def build_extraction_service(resources: Resources) -> ExtractionService:
    database = resources.database
    return ExtractionService(
        documents=DocumentRepository(database),
        extractions=ExtractionDB(database),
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
