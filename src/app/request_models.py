from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_PASSWORD_MAX = 128  # bounds hashing cost per request

# The owner role is only given at signup.
GrantableRole = Literal["admin", "member"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _WithEmail(_Strict):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class SignupRequest(_WithEmail):
    password: str = Field(min_length=1, max_length=_PASSWORD_MAX)
    name: str = Field(min_length=1, max_length=120)
    organization_name: str = Field(min_length=1, max_length=160)


class LoginRequest(_WithEmail):
    password: str = Field(min_length=1, max_length=_PASSWORD_MAX)


class RefreshRequest(_Strict):
    refresh_token: str = Field(min_length=20, max_length=200)


class AddMemberRequest(_WithEmail):
    name: str = Field(min_length=1, max_length=120)
    # Initial password, shared with the new member by whoever adds them.
    password: str = Field(min_length=1, max_length=_PASSWORD_MAX)
    role: GrantableRole = "member"


class ChangeRoleRequest(_Strict):
    role: GrantableRole


class CreateApiKeyRequest(_Strict):
    name: str = Field(min_length=1, max_length=80)


class UpgradeRequest(_Strict):
    plan: str = Field(min_length=1, max_length=32)


class VerifyPaymentRequest(_Strict):
    """The three values Razorpay Checkout hands to its success handler."""

    razorpay_payment_id: str = Field(min_length=1, max_length=64)
    razorpay_subscription_id: str = Field(min_length=1, max_length=64)
    razorpay_signature: str = Field(min_length=1, max_length=128)
