"""
Outbound webhook settings, for dashboard users (changes need owner or admin):

    GET    /api/webhooks                       endpoints
    POST   /api/webhooks                       register; the signing secret is shown once
    GET    /api/webhooks/events                event types an endpoint can subscribe to
    GET    /api/webhooks/{id}
    PATCH  /api/webhooks/{id}                  url, events, description, active
    DELETE /api/webhooks/{id}
    POST   /api/webhooks/{id}/rotate-secret    new secret, shown once
    POST   /api/webhooks/{id}/test             queue a webhook.test event
    GET    /api/webhooks/{id}/deliveries       recent deliveries and their attempts
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from src.account.dependencies import CurrentUser, ResourcesDep, require_roles
from src.common.auth.principal import Principal, Role
from src.common.resources import Resources
from src.webhooks.models import (
    SUBSCRIBABLE_EVENTS,
    CreatedWebhookResponse,
    CreateWebhookRequest,
    DeliveryListResponse,
    DeliveryResponse,
    UpdateWebhookRequest,
    WebhookEvent,
    WebhookListResponse,
    WebhookResponse,
)
from src.webhooks.repositories import WebhookDeliveryRepository, WebhookEndpointRepository
from src.webhooks.service import WebhookService

router = APIRouter()


def build_webhook_service(resources: Resources) -> WebhookService:
    database = resources.mongo.database
    return WebhookService(
        endpoints=WebhookEndpointRepository(database),
        deliveries=WebhookDeliveryRepository(database),
        queue=resources.queue,
        settings=resources.settings.webhooks,
        transport=resources.http_transport,
        cipher=resources.cipher,
    )


def get_webhook_service(resources: ResourcesDep) -> WebhookService:
    return build_webhook_service(resources)


ServiceDep = Annotated[WebhookService, Depends(get_webhook_service)]
Admin = Annotated[Principal, Depends(require_roles(Role.OWNER, Role.ADMIN))]


def _created(record: dict, service: WebhookService) -> CreatedWebhookResponse:
    return CreatedWebhookResponse(
        **WebhookResponse.from_record(record).model_dump(), secret=service.reveal_secret(record)
    )


@router.get("", response_model=WebhookListResponse, summary="List webhook endpoints")
async def list_webhooks(principal: CurrentUser, service: ServiceDep) -> WebhookListResponse:
    return WebhookListResponse(items=[WebhookResponse.from_record(r) for r in await service.list(principal)])


@router.post("", response_model=CreatedWebhookResponse, status_code=status.HTTP_201_CREATED, summary="Add an endpoint")
async def create_webhook(body: CreateWebhookRequest, principal: Admin, service: ServiceDep) -> CreatedWebhookResponse:
    return _created(await service.create(principal, body), service)


@router.get("/events", response_model=list[WebhookEvent], summary="Event types you can subscribe to")
async def list_events(principal: CurrentUser) -> list[WebhookEvent]:
    return list(SUBSCRIBABLE_EVENTS)


@router.get("/{endpoint_id}", response_model=WebhookResponse)
async def get_webhook(endpoint_id: str, principal: CurrentUser, service: ServiceDep) -> WebhookResponse:
    return WebhookResponse.from_record(await service.get(principal, endpoint_id))


@router.patch("/{endpoint_id}", response_model=WebhookResponse)
async def update_webhook(
    endpoint_id: str, body: UpdateWebhookRequest, principal: Admin, service: ServiceDep
) -> WebhookResponse:
    return WebhookResponse.from_record(await service.update(principal, endpoint_id, body))


@router.delete("/{endpoint_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(endpoint_id: str, principal: Admin, service: ServiceDep) -> Response:
    await service.delete(principal, endpoint_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{endpoint_id}/rotate-secret", response_model=CreatedWebhookResponse)
async def rotate_secret(endpoint_id: str, principal: Admin, service: ServiceDep) -> CreatedWebhookResponse:
    return _created(await service.rotate_secret(principal, endpoint_id), service)


@router.post("/{endpoint_id}/test", response_model=DeliveryResponse, status_code=status.HTTP_202_ACCEPTED)
async def send_test(endpoint_id: str, principal: Admin, service: ServiceDep) -> DeliveryResponse:
    return DeliveryResponse.from_record(await service.send_test(principal, endpoint_id))


@router.get("/{endpoint_id}/deliveries", response_model=DeliveryListResponse)
async def list_deliveries(endpoint_id: str, principal: CurrentUser, service: ServiceDep) -> DeliveryListResponse:
    return DeliveryListResponse(
        items=[DeliveryResponse.from_record(r) for r in await service.deliveries(principal, endpoint_id)]
    )
