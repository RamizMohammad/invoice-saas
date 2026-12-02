"""
The document types this service extracts. Only invoices for now.

    name           "invoice", stored on every document
    result_schema  result and line-item models (corrections, export, GET /v1/doc-types)
    mime_types     file formats it accepts

The extractor is built once per process and settings object, on first use, so
the API (which never extracts) does not load OpenCV or the Gemini SDK. Tests
replace it with `override_extractor`.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Protocol, get_args

from pydantic import BaseModel

from src.common.config import Settings
from src.extraction.models.invoice import InvoiceExtraction, LineItem
from src.extraction.models.outcome import EngineRequest, ExtractionOutcome


class Extractor(Protocol):
    doc_type: str

    @property
    def engine_names(self) -> list[str]: ...

    async def extract(self, request: EngineRequest) -> ExtractionOutcome: ...


def _unwrap_model(annotation: Any) -> type[BaseModel] | None:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    for arg in get_args(annotation):
        if isinstance(arg, type) and issubclass(arg, BaseModel):
            return arg
    return None


@dataclass(frozen=True)
class ResultSchema:
    result_model: type[BaseModel]
    line_item_model: type[BaseModel]
    line_items_key: str = "line_items"

    def field_paths(self) -> list[str]:
        """Every leaf path outside the line items, e.g. "invoice.invoice_number"."""
        paths: list[str] = []

        def walk(model: type[BaseModel], prefix: str) -> None:
            for name, info in model.model_fields.items():
                if not prefix and name == self.line_items_key:
                    continue
                path = f"{prefix}.{name}" if prefix else name
                nested = _unwrap_model(info.annotation)
                if nested is not None:
                    walk(nested, path)
                else:
                    paths.append(path)

        walk(self.result_model, "")
        return paths

    def line_item_fields(self) -> list[str]:
        return list(self.line_item_model.model_fields)


PDF_AND_IMAGES = (
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/bmp",
    "image/tiff",
)


@dataclass(frozen=True)
class DocumentTypeSpec:
    name: str
    label: str
    description: str
    result_schema: ResultSchema
    mime_types: tuple[str, ...] = PDF_AND_IMAGES


INVOICE = DocumentTypeSpec(
    name="invoice",
    label="Invoice",
    description="Tax invoices and e-invoices: header, parties, GST, signature, QR/IRN and line items.",
    result_schema=ResultSchema(InvoiceExtraction, LineItem),
)
_TYPES: dict[str, DocumentTypeSpec] = {INVOICE.name: INVOICE}


def document_types() -> list[DocumentTypeSpec]:
    return list(_TYPES.values())


def registered_doc_types() -> list[str]:
    return sorted(_TYPES)


def get_document_type(name: str) -> DocumentTypeSpec:
    if name not in _TYPES:
        raise LookupError(f"Unknown document type '{name}'")
    return _TYPES[name]


def get_result_schema(doc_type: str) -> ResultSchema:
    return get_document_type(doc_type).result_schema


# --------------------------------------------------------------------------
# Extractors
# --------------------------------------------------------------------------


def configured_engine_names(settings: Settings) -> list[str]:
    """The engines build_invoice_extractor would build, read from settings alone (nothing is imported)."""
    if settings.engine.remote:
        return ["remote"]  # the app container: the extraction container picks the engine
    names = []
    if settings.lightocr.enabled:
        names.append("lightocr")
    if settings.gemini.enabled:
        names.append("gemini")
    return names


_BUILT: dict[tuple[str, int], Extractor] = {}
_OVERRIDES: dict[str, Extractor] = {}


def get_extractor(doc_type: str, settings: Settings) -> Extractor:
    if doc_type in _OVERRIDES:
        return _OVERRIDES[doc_type]
    get_document_type(doc_type)
    key = (doc_type, id(settings))
    if key not in _BUILT:
        if settings.engine.remote:
            from src.app.core.engine_client import RemoteExtractor

            _BUILT[key] = RemoteExtractor(settings.engine)
        else:
            from src.extraction.extract import build_invoice_extractor

            _BUILT[key] = build_invoice_extractor(settings)
    return _BUILT[key]


def built_extractor(doc_type: str) -> Extractor | None:
    """The extractor already in use for a type (an override, or one built earlier), without building one."""
    if doc_type in _OVERRIDES:
        return _OVERRIDES[doc_type]
    return next((e for (name, _), e in _BUILT.items() if name == doc_type), None)


@contextmanager
def override_extractor(doc_type: str, extractor: Extractor) -> Iterator[None]:
    _OVERRIDES[doc_type] = extractor
    try:
        yield
    finally:
        _OVERRIDES.pop(doc_type, None)
