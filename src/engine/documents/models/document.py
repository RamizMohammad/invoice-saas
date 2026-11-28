"""
Document domain: document types, statuses and the allowed status transitions.

A document is one uploaded file of one registered type (invoice, bank
statement, payment advice, ...; see src/engine/extraction/registry.py). Its lifecycle:

    uploaded ──► queued ──► processing ──► extracted ──► reviewed
                   ▲            │              │             │
                   │            ▼              │             │
                   └──────── failed ◄──────────┘             │
                   └─────────────────────────────────────────┘ (re-extract)

Every status write goes through `can_transition`, so no code path can move a
document into a state the lifecycle does not allow.
"""

from __future__ import annotations

from enum import StrEnum


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    EXTRACTED = "extracted"
    FAILED = "failed"
    REVIEWED = "reviewed"


class DocumentSource(StrEnum):
    DASHBOARD = "dashboard"
    API = "api"


_TRANSITIONS: dict[DocumentStatus, frozenset[DocumentStatus]] = {
    DocumentStatus.UPLOADED: frozenset({DocumentStatus.QUEUED}),
    DocumentStatus.QUEUED: frozenset({DocumentStatus.PROCESSING, DocumentStatus.FAILED}),
    # processing -> processing: a worker retry after a crash picks the job up again.
    DocumentStatus.PROCESSING: frozenset({DocumentStatus.PROCESSING, DocumentStatus.EXTRACTED, DocumentStatus.FAILED}),
    DocumentStatus.EXTRACTED: frozenset({DocumentStatus.REVIEWED, DocumentStatus.QUEUED}),
    DocumentStatus.FAILED: frozenset({DocumentStatus.QUEUED}),
    DocumentStatus.REVIEWED: frozenset({DocumentStatus.REVIEWED, DocumentStatus.QUEUED}),
}

# States from which an extraction may be (re)started.
EXTRACTABLE = frozenset(status for status, targets in _TRANSITIONS.items() if DocumentStatus.QUEUED in targets)


def can_transition(current: DocumentStatus, target: DocumentStatus) -> bool:
    return target in _TRANSITIONS[current]


def allowed_sources(target: DocumentStatus) -> list[DocumentStatus]:
    """Every status from which `target` is reachable, for atomic conditional updates."""
    return [status for status, targets in _TRANSITIONS.items() if target in targets]
