"""
Template CRUD and resolution.

resolve() is what extraction and export call: the named template, else the
tenant's default for the type, else built-in defaults. Field lists are
checked against the document type's result schema, so a template cannot
name a field that does not exist.
"""

from __future__ import annotations

from typing import Any

from pymongo.errors import DuplicateKeyError

from src.common.auth.principal import Principal
from src.common.db.repository import Document
from src.common.errors.exceptions import BadRequestError, ConflictError, NotFoundError
from src.extraction.registry import get_result_schema
from src.templates.models.template_models import CreateTemplateRequest, TemplateSettings, UpdateTemplateRequest
from src.templates.repositories.template_repository import TemplateRepository

_SETTINGS_KEYS = tuple(TemplateSettings.model_fields)


def _check_fields(doc_type: str, settings: dict[str, Any]) -> None:
    try:
        schema = get_result_schema(doc_type)
    except LookupError:
        raise BadRequestError(f"Unknown document type '{doc_type}'.") from None
    known_fields = set(schema.field_paths())
    known_items = set(schema.line_item_fields())
    problems = [f for f in settings.get("fields") or [] if f not in known_fields]
    problems += [f"line_items.{f}" for f in settings.get("line_item_fields") or [] if f not in known_items]
    label_ok = known_fields | {f"line_items.{f}" for f in known_items}
    problems += [f for f in settings.get("labels") or {} if f not in label_ok]
    if problems:
        raise BadRequestError("Unknown field names in template.", details={"unknown_fields": problems})


class TemplateService:
    def __init__(self, repository: TemplateRepository) -> None:
        self._templates = repository

    async def create(self, principal: Principal, request: CreateTemplateRequest) -> Document:
        settings = request.model_dump(include=set(_SETTINGS_KEYS))
        _check_fields(request.doc_type, settings)
        try:
            record = await self._templates.create(
                principal.tenant_id,
                {
                    "name": request.name,
                    "doc_type": request.doc_type,
                    "description": request.description,
                    "is_default": request.is_default,
                    "settings": settings,
                    "created_by": principal.user_id,
                },
            )
        except DuplicateKeyError:
            raise ConflictError("A template with this name already exists.") from None
        if request.is_default:
            await self._templates.clear_default(principal.tenant_id, request.doc_type, except_id=record["_id"])
        return record

    async def list(self, principal: Principal, doc_type: str | None) -> list[Document]:
        return await self._templates.list(principal.tenant_id, doc_type)

    async def get(self, principal: Principal, template_id: str) -> Document:
        record = await self._templates.get(principal.tenant_id, template_id)
        if record is None:
            raise NotFoundError("Template not found.")
        return record

    async def update(self, principal: Principal, template_id: str, request: UpdateTemplateRequest) -> Document:
        current = await self.get(principal, template_id)
        changes = request.model_dump(exclude_unset=True)
        settings = {**current.get("settings", {})}
        for key in _SETTINGS_KEYS:
            if key in changes:
                settings[key] = changes.pop(key)
        _check_fields(current["doc_type"], settings)
        try:
            record = await self._templates.update(principal.tenant_id, template_id, {**changes, "settings": settings})
        except DuplicateKeyError:
            raise ConflictError("A template with this name already exists.") from None
        if record is None:
            raise NotFoundError("Template not found.")
        if changes.get("is_default"):
            await self._templates.clear_default(principal.tenant_id, record["doc_type"], except_id=template_id)
        return record

    async def delete(self, principal: Principal, template_id: str) -> None:
        if not await self._templates.delete(principal.tenant_id, template_id):
            raise NotFoundError("Template not found.")

    async def resolve(
        self, tenant_id: str, doc_type: str, template_id: str | None
    ) -> tuple[str | None, TemplateSettings]:
        """(template_id used, settings). A named template must exist and match the type."""
        if template_id:
            record = await self._templates.get(tenant_id, template_id)
            if record is None:
                raise NotFoundError("Template not found.")
            if record["doc_type"] != doc_type:
                raise BadRequestError(f"Template is for '{record['doc_type']}' documents, not '{doc_type}'.")
        else:
            record = await self._templates.get_default(tenant_id, doc_type)
        if record is None:
            return None, TemplateSettings()
        return record["_id"], TemplateSettings(**record.get("settings", {}))
