"""
Template routes (any member can read; owners and admins can change):

    GET    /api/templates               ?doc_type=invoice
    POST   /api/templates
    GET    /api/templates/{id}
    PATCH  /api/templates/{id}
    DELETE /api/templates/{id}
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from src.account.dependencies import CurrentUser, ResourcesDep, require_roles
from src.common.auth.principal import Principal, Role
from src.templates.models.template_models import (
    CreateTemplateRequest,
    TemplateListResponse,
    TemplateResponse,
    UpdateTemplateRequest,
)
from src.templates.repositories.template_repository import TemplateRepository
from src.templates.services.template_service import TemplateService

router = APIRouter()

TemplateAdmin = Annotated[Principal, Depends(require_roles(Role.OWNER, Role.ADMIN))]


def get_template_service(resources: ResourcesDep) -> TemplateService:
    return TemplateService(TemplateRepository(resources.mongo.database))


TemplateServiceDep = Annotated[TemplateService, Depends(get_template_service)]


@router.get("", response_model=TemplateListResponse, summary="List templates")
async def list_templates(
    principal: CurrentUser, service: TemplateServiceDep, doc_type: str | None = None
) -> TemplateListResponse:
    records = await service.list(principal, doc_type)
    return TemplateListResponse(items=[TemplateResponse.from_record(r) for r in records])


@router.post("", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED, summary="Create a template")
async def create_template(
    body: CreateTemplateRequest, principal: TemplateAdmin, service: TemplateServiceDep
) -> TemplateResponse:
    return TemplateResponse.from_record(await service.create(principal, body))


@router.get("/{template_id}", response_model=TemplateResponse, summary="Template details")
async def get_template(template_id: str, principal: CurrentUser, service: TemplateServiceDep) -> TemplateResponse:
    return TemplateResponse.from_record(await service.get(principal, template_id))


@router.patch("/{template_id}", response_model=TemplateResponse, summary="Update a template")
async def update_template(
    template_id: str, body: UpdateTemplateRequest, principal: TemplateAdmin, service: TemplateServiceDep
) -> TemplateResponse:
    return TemplateResponse.from_record(await service.update(principal, template_id, body))


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a template")
async def delete_template(template_id: str, principal: TemplateAdmin, service: TemplateServiceDep) -> Response:
    await service.delete(principal, template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
