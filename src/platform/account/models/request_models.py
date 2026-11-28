from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_PASSWORD_MAX = 128  # Argon2 accepts more; this bounds hashing cost per request.


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SignupRequest(_Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=_PASSWORD_MAX)
    name: str = Field(min_length=1, max_length=120)
    organization_name: str = Field(min_length=1, max_length=160)

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class LoginRequest(_Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=_PASSWORD_MAX)

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class RefreshRequest(_Strict):
    refresh_token: str = Field(min_length=20, max_length=200)


class LogoutRequest(RefreshRequest):
    pass


class CreateApiKeyRequest(_Strict):
    name: str = Field(min_length=1, max_length=80)
