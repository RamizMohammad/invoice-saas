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
            id=user["_id"],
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


class MeResponse(BaseModel):
    user: UserInfo
    account: AccountInfo


class MemberListResponse(BaseModel):
    items: list[UserInfo]
