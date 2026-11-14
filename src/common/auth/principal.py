"""Who is making the request, after authentication."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class AuthMethod(StrEnum):
    USER = "user"  # dashboard user with a JWT
    API_KEY = "api_key"  # external developer integration


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    method: AuthMethod
    role: Role
    user_id: str | None = None
    api_key_id: str | None = None
