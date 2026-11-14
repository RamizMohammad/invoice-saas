"""
The document type registry.

A document type is one package under src/ with a `doc_type.py` that calls
`register_document_type(DocumentTypeSpec(...))`. The spec says everything
the platform needs:

    name            "invoice", stored on every document
    slug            URL segment: /api/<slug>/upload, /api/<slug>/{id}/fields, ...
    extractor       factory(settings) -> Extractor
    result_schema   result and line-item models (templates, corrections, export)
    mime_types      file formats it accepts

Routes, the public API, templates, the worker and GET /api/doc-types all
read the registry, so a new type needs no edits outside its own package.
Extractors are built once per process and settings object, because building
one opens the Gemini client. Tests replace one with `override_extractor`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Protocol, get_args

from pydantic import BaseModel

from src.common.config.settings import Settings
from src.extraction.engines.base import EngineRequest
from src.extraction.models.outcome import ExtractionOutcome


class Extractor(Protocol):
    doc_type: str

    @property
    def engine_names(self) -> list[str]: ...

    async def extract(self, request: EngineRequest) -> ExtractionOutcome: ...


ExtractorFactory = Callable[[Settings], Extractor]

_FACTORIES: dict[str, ExtractorFactory] = {}
_BUILT: dict[tuple[str, int], Extractor] = {}
_OVERRIDES: dict[str, Extractor] = {}


def register_extractor(doc_type: str, factory: ExtractorFactory) -> None:
    _FACTORIES[doc_type] = factory


def get_extractor(doc_type: str, settings: Settings) -> Extractor:
    if doc_type in _OVERRIDES:
        return _OVERRIDES[doc_type]
    key = (doc_type, id(settings))
    if key not in _BUILT:
        if doc_type not in _FACTORIES:
            raise LookupError(f"No extractor registered for document type '{doc_type}'")
        _BUILT[key] = _FACTORIES[doc_type](settings)
    return _BUILT[key]


@contextmanager
def override_extractor(doc_type: str, extractor: Extractor) -> Iterator[None]:
    _OVERRIDES[doc_type] = extractor
    try:
        yield
    finally:
        _OVERRIDES.pop(doc_type, None)


# --------------------------------------------------------------------------
# Result schemas: which fields a document type's extraction has. Templates
# validate their field lists against it, corrections validate new values
# against it, and export orders columns by it.
# --------------------------------------------------------------------------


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


_SCHEMAS: dict[str, ResultSchema] = {}


def register_result_schema(doc_type: str, schema: ResultSchema) -> None:
    _SCHEMAS[doc_type] = schema


def get_result_schema(doc_type: str) -> ResultSchema:
    if doc_type not in _SCHEMAS:
        raise LookupError(f"No result schema registered for document type '{doc_type}'")
    return _SCHEMAS[doc_type]


def registered_doc_types() -> list[str]:
    return sorted(_TYPES)


# --------------------------------------------------------------------------
# Document types
# --------------------------------------------------------------------------

PDF_AND_IMAGES = (
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/bmp",
    "image/tiff",
)
SPREADSHEETS = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "text/csv")


@dataclass(frozen=True)
class DocumentTypeSpec:
    name: str
    slug: str
    label: str
    description: str
    extractor: ExtractorFactory
    result_schema: ResultSchema
    mime_types: tuple[str, ...] = PDF_AND_IMAGES
    # Optional extra routes for this type only: called with the type's router.
    extra_routes: Callable[[Any], None] | None = None


_TYPES: dict[str, DocumentTypeSpec] = {}


def register_document_type(spec: DocumentTypeSpec) -> None:
    existing = next((t for t in _TYPES.values() if t.slug == spec.slug and t.name != spec.name), None)
    if existing is not None:
        raise ValueError(f"slug '{spec.slug}' is already used by '{existing.name}'")
    _TYPES[spec.name] = spec
    register_extractor(spec.name, spec.extractor)
    register_result_schema(spec.name, spec.result_schema)


def get_document_type(name: str) -> DocumentTypeSpec:
    if name not in _TYPES:
        raise LookupError(f"Unknown document type '{name}'")
    return _TYPES[name]


def document_types() -> list[DocumentTypeSpec]:
    return list(_TYPES.values())
