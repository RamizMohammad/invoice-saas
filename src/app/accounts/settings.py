"""
Settings for the accounts app.

Read from environment variables prefixed with ACCOUNTS_, so they never mix
with the extraction service's settings even in one .env file, e.g.
    ACCOUNTS_AUTH__JWT_SECRET=<random, 32+ characters>
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.common.config import AppSettings, DatabaseSettings, Environment, RedisSettings

_DEV_SECRET = "dev-only-insecure-secret-change-me"


class AccountsAppSettings(AppSettings):
    name: str = "Accounts"


class AccountsDatabaseSettings(DatabaseSettings):
    # Same server as DATABASE__URL, its own database (its tables share names with the extraction ones).
    database_name: str | None = "accounts"


class AuthSettings(BaseModel):
    # HS256 signing key for access tokens. Must be set outside development.
    jwt_secret: SecretStr = SecretStr(_DEV_SECRET)
    jwt_issuer: str = "extraction-platform-accounts"
    access_token_ttl_seconds: int = 15 * 60
    refresh_token_ttl_seconds: int = 30 * 24 * 3600
    password_min_length: int = 10
    # Server-side secret mixed into API-key hashes (HMAC-SHA256). Must be set outside development;
    # changing it invalidates every issued key.
    api_key_pepper: SecretStr = SecretStr(_DEV_SECRET)


class RateLimitSettings(BaseModel):
    enabled: bool = True
    # Per client IP, on signup, login and refresh.
    auth_requests_per_minute: int = 20
    # Per API key, on the customer API (/v1).
    api_requests_per_minute: int = 120


class PlanSettings(BaseModel):
    """
    Monthly document limits per plan, until Razorpay sets plans. A plan set to
    null has no limit. New accounts get `default`.

        ACCOUNTS_PLANS__DEFAULT=free
        ACCOUNTS_PLANS__MONTHLY_DOCUMENTS={"free": 50, "starter": 1000, "pro": 10000}
    """

    default: str = "free"
    monthly_documents: dict[str, int | None] = Field(
        default_factory=lambda: {"free": 50, "starter": 1000, "pro": 10000}
    )

    def limit(self, plan: str) -> int | None:
        # An account on a plan that was removed from settings gets the default plan's limit.
        if plan in self.monthly_documents:
            return self.monthly_documents[plan]
        return self.monthly_documents.get(self.default, 0)


class ExtractionServiceSettings(BaseModel):
    """Where the extraction service is, and the key it expects (its API__KEY)."""

    url: str = "http://localhost:8000"
    api_key: SecretStr | None = None
    timeout_seconds: float = 30.0
    # Uploads larger than this are refused before they are forwarded.
    max_upload_mb: int = 30


class RazorpaySettings(BaseModel):
    """
    Razorpay subscriptions. Create one Razorpay plan per paid plan in the
    Razorpay dashboard, then map our plan names to their ids:

        ACCOUNTS_RAZORPAY__KEY_ID=rzp_live_...
        ACCOUNTS_RAZORPAY__KEY_SECRET=...
        ACCOUNTS_RAZORPAY__WEBHOOK_SECRET=...         (Dashboard -> Webhooks)
        ACCOUNTS_RAZORPAY__PLAN_IDS={"starter": "plan_Abc", "pro": "plan_Def"}

    Billing is off until the key id and secret are set. The webhook URL is
    https://<app host>/api/billing/webhook, with the subscription.* events.
    """

    key_id: str = ""
    key_secret: SecretStr | None = None
    webhook_secret: SecretStr | None = None
    plan_ids: dict[str, str] = Field(default_factory=dict)
    # Billing cycles a subscription runs for before it ends (120 monthly cycles = 10 years).
    total_count: int = 120
    api_url: str = "https://api.razorpay.com/v1"
    timeout_seconds: float = 20.0

    @property
    def enabled(self) -> bool:
        return bool(self.key_id and self.key_secret and self.key_secret.get_secret_value())

    def plan_for(self, razorpay_plan_id: str) -> str | None:
        return next((plan for plan, pid in self.plan_ids.items() if pid == razorpay_plan_id), None)


class AccountsSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ACCOUNTS_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        # `KEY=` with no value means unset (the default), not an empty string.
        env_ignore_empty=True,
        extra="ignore",
        frozen=True,
    )

    app: AccountsAppSettings = Field(default_factory=AccountsAppSettings)
    # Shared with the extraction service: read from DATABASE__* and REDIS__* (no ACCOUNTS_ prefix).
    database: AccountsDatabaseSettings = Field(default_factory=AccountsDatabaseSettings, validation_alias="database")
    redis: RedisSettings = Field(default_factory=RedisSettings, validation_alias="redis")
    auth: AuthSettings = Field(default_factory=AuthSettings)
    rate_limit: RateLimitSettings = Field(default_factory=RateLimitSettings)
    extraction: ExtractionServiceSettings = Field(default_factory=ExtractionServiceSettings)
    plans: PlanSettings = Field(default_factory=PlanSettings)
    razorpay: RazorpaySettings = Field(default_factory=RazorpaySettings)

    @model_validator(mode="after")
    def _require_secret_outside_development(self) -> AccountsSettings:
        if self.app.environment in (Environment.STAGING, Environment.PRODUCTION):
            secret = self.auth.jwt_secret.get_secret_value()
            if secret == _DEV_SECRET or len(secret) < 32:
                raise ValueError("ACCOUNTS_AUTH__JWT_SECRET must be set to a random value of at least 32 characters")
            pepper = self.auth.api_key_pepper.get_secret_value()
            if pepper == _DEV_SECRET or len(pepper) < 32:
                raise ValueError(
                    "ACCOUNTS_AUTH__API_KEY_PEPPER must be set to a random value of at least 32 characters"
                )
            if self.razorpay.enabled and not (
                self.razorpay.webhook_secret and self.razorpay.webhook_secret.get_secret_value()
            ):
                raise ValueError("ACCOUNTS_RAZORPAY__WEBHOOK_SECRET must be set when Razorpay is configured")
            if self.extraction.api_key is None:
                raise ValueError("ACCOUNTS_EXTRACTION__API_KEY must be set to the extraction service's API__KEY")
        return self


@lru_cache(maxsize=1)
def get_accounts_settings() -> AccountsSettings:
    return AccountsSettings()
