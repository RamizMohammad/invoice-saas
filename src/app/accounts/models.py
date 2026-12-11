""" """

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from src.app.core.db import Document

# ---- request models ------------------------------------------------------------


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


# ---- response models -----------------------------------------------------------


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


class BillingPlan(BaseModel):
    name: str
    monthly_documents: int | None
    # False for plans that are not sold through Razorpay (the free plan, or one without a plan id).
    purchasable: bool


class BillingInfo(BaseModel):
    """`enabled` is false until Razorpay keys are configured on the server."""

    enabled: bool
    key_id: str | None
    plan: str
    subscription_status: str | None
    subscription_plan: str | None
    renews_at: datetime | None
    plans: list[BillingPlan]


class SubscriptionCheckout(BaseModel):
    """Open Razorpay Checkout with `key` = key_id and `subscription_id`."""

    subscription_id: str
    key_id: str
    plan: str
    # Razorpay's hosted payment page, for clients that cannot run Checkout.
    short_url: str | None = None
