"""
Extraction templates: a tenant's per-document-type settings, applied when an
extraction starts and when it is exported.

    excluded_pans      PANs (or GSTINs, reduced to their PAN) of parties whose
                       GSTIN must never be read as the supplier's: the tenant
                       itself, its logistics partners. Replaces the base
                       project's hard-coded exclusion.
    fields             header fields to export, in order (default: all)
    line_item_fields   line item columns to export, in order (default: all)
    labels             column headings for export, by field path
    review_threshold   fields below this confidence are flagged in exports
    is_default         used when an extraction names no template; one per type
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

_PAN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def _normalise_pans(values: list[str]) -> list[str]:
    pans: list[str] = []
    for raw in values:
        value = raw.strip().upper()
        if len(value) == 15:  # a GSTIN: characters 3-12 are the PAN
            value = value[2:12]
        if not _PAN.match(value):
            raise ValueError(f"'{raw}' is not a PAN or GSTIN")
        if value not in pans:
            pans.append(value)
    return pans


class TemplateSettings(BaseModel):
    excluded_pans: list[str] = Field(default_factory=list, max_length=50)
    fields: list[str] | None = Field(default=None, max_length=200)
    line_item_fields: list[str] | None = Field(default=None, max_length=50)
    labels: dict[str, str] = Field(default_factory=dict)
    review_threshold: float = Field(default=0.8, ge=0, le=1)

    @field_validator("excluded_pans")
    @classmethod
    def _pans(cls, value: list[str]) -> list[str]:
        return _normalise_pans(value)


class CreateTemplateRequest(TemplateSettings):
    name: str = Field(min_length=1, max_length=100)
    doc_type: str = "invoice"
    description: str | None = Field(default=None, max_length=500)
    is_default: bool = False


class UpdateTemplateRequest(BaseModel):
    """Only the fields sent are changed."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    is_default: bool | None = None
    excluded_pans: list[str] | None = Field(default=None, max_length=50)
    fields: list[str] | None = Field(default=None, max_length=200)
    line_item_fields: list[str] | None = Field(default=None, max_length=50)
    labels: dict[str, str] | None = None
    review_threshold: float | None = Field(default=None, ge=0, le=1)

    @field_validator("excluded_pans")
    @classmethod
    def _pans(cls, value: list[str] | None) -> list[str] | None:
        return _normalise_pans(value) if value is not None else None


class TemplateResponse(TemplateSettings):
    id: str
    name: str
    doc_type: str
    description: str | None
    is_default: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> TemplateResponse:
        return cls(
            id=record["_id"],
            name=record["name"],
            doc_type=record["doc_type"],
            description=record.get("description"),
            is_default=record.get("is_default", False),
            created_at=record["created_at"],
            updated_at=record["updated_at"],
            **record.get("settings", {}),
        )


class TemplateListResponse(BaseModel):
    items: list[TemplateResponse]
