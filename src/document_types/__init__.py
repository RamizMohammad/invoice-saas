"""
Discovers the document types the platform serves.

Every package directly under src/document_types/ that has a `doc_type.py`
is a document type: importing that module registers it
(src/engine/extraction/registry.py). The API and the worker both call
`load_document_types()`, so adding a type is one new package here and
nothing else.
"""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil

from src.engine.extraction.registry import document_types

_loaded = False


def load_document_types() -> None:
    global _loaded
    if _loaded:
        return
    for module in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if not module.ispkg:
            continue
        name = f"{__name__}.{module.name}.doc_type"
        if importlib.util.find_spec(name) is not None:
            importlib.import_module(name)
    _loaded = True
    if not document_types():
        raise RuntimeError("No document types found (no src/document_types/<type>/doc_type.py)")
