from __future__ import annotations

from src.engine.documents.models.document import EXTRACTABLE, DocumentStatus, allowed_sources, can_transition


def test_lifecycle_allows_only_forward_moves_and_retries():
    assert can_transition(DocumentStatus.UPLOADED, DocumentStatus.QUEUED)
    assert can_transition(DocumentStatus.PROCESSING, DocumentStatus.EXTRACTED)
    assert can_transition(DocumentStatus.FAILED, DocumentStatus.QUEUED)
    assert not can_transition(DocumentStatus.UPLOADED, DocumentStatus.EXTRACTED)
    assert not can_transition(DocumentStatus.PROCESSING, DocumentStatus.QUEUED)


def test_extractable_states():
    assert set(EXTRACTABLE) == {
        DocumentStatus.UPLOADED,
        DocumentStatus.EXTRACTED,
        DocumentStatus.FAILED,
        DocumentStatus.REVIEWED,
    }
    assert DocumentStatus.PROCESSING in allowed_sources(DocumentStatus.EXTRACTED)
