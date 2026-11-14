"""
Outbound webhooks.

emit()     an event happened (an extraction finished): one delivery record
           per subscribed active endpoint, each queued as its own job, so a
           slow receiver never holds up another tenant's or another endpoint's.
deliver()  worker side: POST the stored body, signed fresh each attempt.
           2xx is success. Anything else is retried on the configured
           schedule (10 s, 1 min, 5 min, 30 min, 2 h, 6 h by default), then
           the delivery is marked failed. Redirects are not followed.

The body is serialised once at emit time and stored, so every retry sends
the same bytes and the receiver can de-duplicate on the X-Webhook-Id header.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import timedelta
from typing import Any

import httpx2

from src.common.auth.principal import Principal
from src.common.config.settings import WebhookSettings
from src.common.context.request_context import RequestContext
from src.common.db.repository import Document, new_id, utcnow
from src.common.errors.exceptions import BadRequestError, NotFoundError
from src.common.observability import metrics
from src.common.queue.redis_queue import JobQueue
from src.common.security.crypto import Cipher
from src.webhooks.models import CreateWebhookRequest, DeliveryStatus, UpdateWebhookRequest, WebhookEvent
from src.webhooks.repositories import WebhookDeliveryRepository, WebhookEndpointRepository
from src.webhooks.signing import SIGNATURE_HEADER, new_signing_secret, signature_header
from src.webhooks.targets import UnsafeTargetError, assert_public_target, validate_endpoint_url

logger = logging.getLogger(__name__)

DELIVER_TASK = "deliver_webhook"
USER_AGENT = "ExtractionPlatform-Webhooks/1"
_MAX_ERROR = 300


class WebhookService:
    def __init__(
        self,
        *,
        endpoints: WebhookEndpointRepository,
        deliveries: WebhookDeliveryRepository,
        queue: JobQueue,
        settings: WebhookSettings,
        transport: httpx2.AsyncBaseTransport | None = None,
        cipher: Cipher | None = None,
    ) -> None:
        self._endpoints = endpoints
        self._deliveries = deliveries
        self._queue = queue
        self._settings = settings
        self._transport = transport
        self._cipher = cipher or Cipher({}, None)

    def _sealed(self, tenant_id: str, secret: str) -> dict[str, str]:
        return {"secret": self._cipher.encrypt_text(secret, tenant_id), "secret_hint": "…" + secret[-4:]}

    def reveal_secret(self, record: Document) -> str:
        return self._cipher.decrypt_text(record["secret"], record["tenant_id"])

    # -- endpoint management (dashboard) --------------------------------------

    async def create(self, principal: Principal, body: CreateWebhookRequest) -> Document:
        url = validate_endpoint_url(body.url, self._settings)
        if await self._endpoints.count(principal.tenant_id) >= self._settings.max_endpoints_per_tenant:
            raise BadRequestError(f"At most {self._settings.max_endpoints_per_tenant} webhook endpoints per account.")
        record = await self._endpoints.create(
            principal.tenant_id,
            {
                "url": url,
                "events": [str(e) for e in body.events],
                "description": body.description,
                "active": True,
                **self._sealed(principal.tenant_id, new_signing_secret()),
                "created_by": principal.user_id,
            },
        )
        logger.info("Webhook endpoint created | endpoint=%s", record["_id"])
        return record

    async def list(self, principal: Principal) -> list[Document]:
        return await self._endpoints.list(principal.tenant_id)

    async def get(self, principal: Principal, endpoint_id: str) -> Document:
        record = await self._endpoints.get(principal.tenant_id, endpoint_id)
        if record is None:
            raise NotFoundError("Webhook endpoint not found.")
        return record

    async def update(self, principal: Principal, endpoint_id: str, body: UpdateWebhookRequest) -> Document:
        values: dict[str, Any] = {}
        if body.url is not None:
            values["url"] = validate_endpoint_url(body.url, self._settings)
        if body.events is not None:
            values["events"] = [str(e) for e in body.events]
        if body.description is not None:
            values["description"] = body.description
        if body.active is not None:
            values["active"] = body.active
        if not values:
            return await self.get(principal, endpoint_id)
        record = await self._endpoints.update(principal.tenant_id, endpoint_id, values)
        if record is None:
            raise NotFoundError("Webhook endpoint not found.")
        return record

    async def rotate_secret(self, principal: Principal, endpoint_id: str) -> Document:
        values = self._sealed(principal.tenant_id, new_signing_secret())
        record = await self._endpoints.update(principal.tenant_id, endpoint_id, values)
        if record is None:
            raise NotFoundError("Webhook endpoint not found.")
        logger.info("Webhook secret rotated | endpoint=%s", endpoint_id)
        return record

    async def delete(self, principal: Principal, endpoint_id: str) -> None:
        if not await self._endpoints.delete(principal.tenant_id, endpoint_id):
            raise NotFoundError("Webhook endpoint not found.")

    async def deliveries(self, principal: Principal, endpoint_id: str) -> list[Document]:
        await self.get(principal, endpoint_id)
        return await self._deliveries.list_for_endpoint(principal.tenant_id, endpoint_id)

    async def send_test(self, principal: Principal, endpoint_id: str) -> Document:
        endpoint = await self.get(principal, endpoint_id)
        event = _event(WebhookEvent.TEST, {"message": "Test event from the extraction platform."})
        return await self._queue_delivery(principal.tenant_id, endpoint, event)

    # -- events -----------------------------------------------------------------

    async def emit(self, tenant_id: str, event_type: WebhookEvent, data: dict[str, Any]) -> int:
        """Queue one delivery per subscribed endpoint. Returns how many were queued."""
        endpoints = await self._endpoints.subscribed(tenant_id, str(event_type))
        if not endpoints:
            return 0
        event = _event(event_type, data)
        for endpoint in endpoints:
            await self._queue_delivery(tenant_id, endpoint, event)
        logger.info("Webhook event emitted | event=%s | type=%s | n=%d", event["id"], event_type, len(endpoints))
        return len(endpoints)

    async def _queue_delivery(self, tenant_id: str, endpoint: Document, event: dict[str, Any]) -> Document:
        delivery = await self._deliveries.create(
            tenant_id,
            {
                "endpoint_id": endpoint["_id"],
                "event_id": event["id"],
                "event_type": event["type"],
                "body": json.dumps(event, ensure_ascii=False, separators=(",", ":"), default=str),
            },
        )
        try:
            await self._queue.enqueue(
                DELIVER_TASK,
                tenant_id,
                delivery["_id"],
                trace_id=RequestContext.get_trace_id(),
                job_id=_job_id(delivery["_id"], 1),
            )
        except Exception:
            # The record stays pending; the event is not lost, and the next emit is unaffected.
            logger.error("Could not enqueue webhook delivery | delivery=%s", delivery["_id"], exc_info=True)
        return delivery

    # -- worker -------------------------------------------------------------------

    async def deliver(self, tenant_id: str, delivery_id: str) -> str | None:
        delivery = await self._deliveries.get(tenant_id, delivery_id)
        if delivery is None or delivery["status"] != DeliveryStatus.PENDING:
            return None
        endpoint = await self._endpoints.get(tenant_id, delivery["endpoint_id"])
        attempt_no = len(delivery.get("attempts") or []) + 1
        if endpoint is None or not endpoint["active"]:
            await self._finish(tenant_id, delivery_id, attempt_no, None, "endpoint deleted or disabled", 0)
            return DeliveryStatus.FAILED

        body = delivery["body"].encode("utf-8")
        status_code: int | None = None
        error: str | None = None
        started = time.monotonic()
        try:
            await assert_public_target(endpoint["url"], self._settings)
            headers = {
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
                "X-Webhook-Id": delivery["event_id"],
                "X-Webhook-Event": delivery["event_type"],
                SIGNATURE_HEADER: signature_header(self.reveal_secret(endpoint), body),
            }
            async with httpx2.AsyncClient(
                timeout=self._settings.timeout_seconds, transport=self._transport, follow_redirects=False
            ) as client:
                response = await client.post(endpoint["url"], content=body, headers=headers)
            status_code = response.status_code
            if not 200 <= status_code < 300:
                error = f"HTTP {status_code}"
        except UnsafeTargetError as exc:
            error = f"refused: {exc}"
        except httpx2.TimeoutException:
            error = "timed out"
        except httpx2.HTTPError as exc:
            error = f"{type(exc).__name__}: {exc}"[:_MAX_ERROR]
        duration_ms = int((time.monotonic() - started) * 1000)

        return await self._finish(tenant_id, delivery_id, attempt_no, status_code, error, duration_ms)

    async def _finish(
        self, tenant_id: str, delivery_id: str, attempt_no: int, status_code: int | None, error: str | None, ms: int
    ) -> str:
        attempt = {"at": utcnow(), "status_code": status_code, "error": error, "duration_ms": ms}
        schedule = self._settings.retry_schedule_seconds
        if error is None:
            values = {"status": DeliveryStatus.SUCCEEDED, "delivered_at": utcnow(), "next_attempt_at": None}
        elif attempt_no <= len(schedule) and not error.startswith("endpoint deleted"):
            delay = schedule[attempt_no - 1]
            values = {"next_attempt_at": utcnow() + timedelta(seconds=delay)}
        else:
            values = {"status": DeliveryStatus.FAILED, "next_attempt_at": None}

        updated = await self._deliveries.record_attempt(tenant_id, delivery_id, attempt, values)
        metrics.WEBHOOK_ATTEMPTS.labels(
            updated["event_type"] if updated else "unknown", "ok" if error is None else "error"
        ).inc()
        if updated is None:
            return DeliveryStatus.SUCCEEDED  # a concurrent duplicate job finished it
        status = updated["status"]
        if status == DeliveryStatus.PENDING:
            await self._queue.enqueue(
                DELIVER_TASK,
                tenant_id,
                delivery_id,
                trace_id=RequestContext.get_trace_id(),
                job_id=_job_id(delivery_id, attempt_no + 1),
                _defer_by=schedule[attempt_no - 1],
            )
        log = logger.info if status == DeliveryStatus.SUCCEEDED else logger.warning
        log(
            "Webhook attempt | delivery=%s | attempt=%d | status=%s | http=%s | error=%s",
            delivery_id,
            attempt_no,
            status,
            status_code,
            error,
        )
        return status


def _event(event_type: WebhookEvent, data: dict[str, Any]) -> dict[str, Any]:
    return {"id": new_id("evt"), "type": str(event_type), "created_at": utcnow().isoformat(), "data": data}


def _job_id(delivery_id: str, attempt: int) -> str:
    return f"webhook-{delivery_id}-{attempt}"
