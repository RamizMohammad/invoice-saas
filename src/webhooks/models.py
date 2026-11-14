from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class WebhookEvent(StrEnum):
    EXTRACTION_COMPLETED = "extraction.completed"  # SUCCESS or PARTIAL_SUCCESS
    EXTRACTION_FAILED = "extraction.failed"
    TEST = "webhook.test"  # sent by POST /api/webhooks/{id}/test, whatever the endpoint subscribes to


SUBSCRIBABLE_EVENTS = [WebhookEvent.EXTRACTION_COMPLETED, WebhookEvent.EXTRACTION_FAILED]


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def _check_events(events: list[WebhookEvent]) -> list[WebhookEvent]:
    if WebhookEvent.TEST in events:
        raise ValueError("webhook.test is not a subscribable event")
    if not events:
        raise ValueError("subscribe to at least one event")
    return list(dict.fromkeys(events))


class CreateWebhookRequest(BaseModel):
    url: str = Field(max_length=2048, description="https endpoint that receives POSTed events")
    events: list[WebhookEvent] = Field(default_factory=lambda: list(SUBSCRIBABLE_EVENTS))
    description: str = Field(default="", max_length=200)

    _events = field_validator("events")(_check_events)


class UpdateWebhookRequest(BaseModel):
    url: str | None = Field(default=None, max_length=2048)
    events: list[WebhookEvent] | None = None
    description: str | None = Field(default=None, max_length=200)
    active: bool | None = None

    @field_validator("events")
    @classmethod
    def _events(cls, value: list[WebhookEvent] | None) -> list[WebhookEvent] | None:
        return None if value is None else _check_events(value)


class WebhookResponse(BaseModel):
    id: str
    url: str
    events: list[WebhookEvent]
    description: str
    active: bool
    secret_hint: str = Field(description="Last characters of the signing secret")
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> WebhookResponse:
        return cls(
            id=record["_id"],
            url=record["url"],
            events=record["events"],
            description=record.get("description") or "",
            active=record["active"],
            secret_hint=record.get("secret_hint") or "…" + record["secret"][-4:],
            created_at=record["created_at"],
            updated_at=record["updated_at"],
        )


class CreatedWebhookResponse(WebhookResponse):
    secret: str
    """Signing secret (whsec_...). Returned at creation and on rotation only."""


class WebhookListResponse(BaseModel):
    items: list[WebhookResponse]


class DeliveryAttemptInfo(BaseModel):
    at: datetime
    status_code: int | None = None
    error: str | None = None
    duration_ms: int


class DeliveryResponse(BaseModel):
    id: str
    endpoint_id: str
    event_id: str
    event_type: str
    status: DeliveryStatus
    attempts: list[DeliveryAttemptInfo]
    next_attempt_at: datetime | None = None
    created_at: datetime
    delivered_at: datetime | None = None

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> DeliveryResponse:
        return cls(
            id=record["_id"],
            endpoint_id=record["endpoint_id"],
            event_id=record["event_id"],
            event_type=record["event_type"],
            status=record["status"],
            attempts=[DeliveryAttemptInfo(**a) for a in record.get("attempts") or []],
            next_attempt_at=record.get("next_attempt_at"),
            created_at=record["created_at"],
            delivered_at=record.get("delivered_at"),
        )


class DeliveryListResponse(BaseModel):
    items: list[DeliveryResponse]
