from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserInfo(BaseModel):
    id: str
    email: str
    name: str
    role: str


class TenantInfo(BaseModel):
    id: str
    name: str
    status: str


class PlanInfo(BaseModel):
    name: str
    display_name: str
    monthly_requests: int | None
    subscription_status: str | None = None
    cancel_at_period_end: bool = False


class UsageInfo(BaseModel):
    """The current billing period, from usage events."""

    period_start: datetime
    period_end: datetime
    requests_processed: int = 0
    requests_in_progress: int = 0
    requests_limit: int | None = None
    requests_remaining: int | None = None
    documents_processed: int = 0
    pages_processed: int = 0


class MeResponse(BaseModel):
    user: UserInfo
    tenant: TenantInfo
    plan: PlanInfo
    usage: UsageInfo


class ApiKeyInfo(BaseModel):
    id: str
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None


class ApiKeyListResponse(BaseModel):
    items: list[ApiKeyInfo]


class CreatedApiKeyResponse(ApiKeyInfo):
    key: str
    """The full key. Returned once, at creation, and never again."""
