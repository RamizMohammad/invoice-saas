from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from src.common.db.repository import Document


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
    created_at: datetime
    last_login_at: datetime | None = None

    @classmethod
    def of(cls, user: Document) -> UserInfo:
        return cls(
            id=user["id"],
            email=user["email"],
            name=user["name"],
            role=user["role"],
            created_at=user["created_at"],
            last_login_at=user.get("last_login_at"),
        )


class AccountInfo(BaseModel):
    id: str
    name: str
    status: str
    plan: str


class MeResponse(BaseModel):
    user: UserInfo
    account: AccountInfo


class MemberListResponse(BaseModel):
    items: list[UserInfo]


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


class UsageResponse(BaseModel):
    """This calendar month (UTC). A null limit means the plan has none."""

    plan: str
    period_start: datetime
    period_end: datetime
    documents_used: int
    documents_limit: int | None
    documents_remaining: int | None
    pages_used: int
