"""
Settings for the accounts app.

Read from environment variables prefixed with ACCOUNTS_, so they never mix
with the extraction service's settings even in one .env file, e.g.

    ACCOUNTS_DATABASE__HOST=localhost
    ACCOUNTS_DATABASE__PASSWORD=...
    ACCOUNTS_AUTH__JWT_SECRET=<random, 32+ characters>
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.common.config.settings import AppSettings, DatabaseSettings, Environment, RedisSettings

_DEV_SECRET = "dev-only-insecure-secret-change-me"


class AccountsAppSettings(AppSettings):
    name: str = "Accounts"


class AccountsDatabaseSettings(DatabaseSettings):
    name: str = "accounts"


class AuthSettings(BaseModel):
    # HS256 signing key for access tokens. Must be set outside development.
    jwt_secret: SecretStr = SecretStr(_DEV_SECRET)
    jwt_issuer: str = "extraction-platform-accounts"
    access_token_ttl_seconds: int = 15 * 60
    refresh_token_ttl_seconds: int = 30 * 24 * 3600
    password_min_length: int = 10


class RateLimitSettings(BaseModel):
    enabled: bool = True
    # Per client IP, on signup, login and refresh.
    auth_requests_per_minute: int = 20


class ExtractionServiceSettings(BaseModel):
    """Where the extraction service is, and the key it expects (its API__KEY)."""

    url: str = "http://localhost:8000"
    api_key: SecretStr | None = None
    timeout_seconds: float = 30.0
    # Uploads larger than this are refused before they are forwarded.
    max_upload_mb: int = 30


class AccountsSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ACCOUNTS_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
        frozen=True,
    )

    app: AccountsAppSettings = Field(default_factory=AccountsAppSettings)
    database: AccountsDatabaseSettings = Field(default_factory=AccountsDatabaseSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    rate_limit: RateLimitSettings = Field(default_factory=RateLimitSettings)
    extraction: ExtractionServiceSettings = Field(default_factory=ExtractionServiceSettings)

    @model_validator(mode="after")
    def _require_secret_outside_development(self) -> AccountsSettings:
        if self.app.environment in (Environment.STAGING, Environment.PRODUCTION):
            secret = self.auth.jwt_secret.get_secret_value()
            if secret == _DEV_SECRET or len(secret) < 32:
                raise ValueError("ACCOUNTS_AUTH__JWT_SECRET must be set to a random value of at least 32 characters")
            if self.extraction.api_key is None:
                raise ValueError("ACCOUNTS_EXTRACTION__API_KEY must be set to the extraction service's API__KEY")
        return self


@lru_cache(maxsize=1)
def get_accounts_settings() -> AccountsSettings:
    return AccountsSettings()
