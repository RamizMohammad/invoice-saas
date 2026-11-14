"""
Typed application settings.

Every setting is read once from the environment (and `.env` in development)
into one immutable object. Modules take what they need from `get_settings()`
instead of calling `os.getenv` at import time, so tests can build a Settings
object directly and nothing reads the environment behind their back.

Groups mirror the infrastructure they configure. Nothing here is specific to
one client: per-tenant configuration lives in the database, not in env vars.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class StorageBackendKind(StrEnum):
    LOCAL = "local"
    S3 = "s3"


class AppSettings(BaseModel):
    name: str = "Extraction Platform"
    version: str = "0.1.0"
    environment: Environment = Environment.DEVELOPMENT
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    # Hard upper bound on any single dependency check in /health, seconds.
    health_check_timeout: float = 2.0

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


class MongoSettings(BaseModel):
    uri: SecretStr = SecretStr("mongodb://localhost:27017")
    database: str = "extraction_platform"
    server_selection_timeout_ms: int = 5000
    connect_timeout_ms: int = 5000
    max_pool_size: int = 50


class RedisSettings(BaseModel):
    url: SecretStr = SecretStr("redis://localhost:6379/0")
    # arq queue the API publishes extraction jobs to and workers consume from.
    queue_name: str = "extraction:queue"


class StorageSettings(BaseModel):
    backend: StorageBackendKind = StorageBackendKind.LOCAL
    # LOCAL backend: directory that holds objects.
    local_root: str = "./var/storage"
    # S3 backend (AWS S3, MinIO, or any S3-compatible store such as GCS interop).
    bucket: str = "extraction-documents"
    endpoint_url: str | None = None
    region: str = "us-east-1"
    access_key_id: SecretStr | None = None
    secret_access_key: SecretStr | None = None


class UploadSettings(BaseModel):
    # Same limits and types as the base project's FileHandler.
    max_file_size_mb: int = 30
    max_pages: int = 100
    allowed_mime_types: list[str] = Field(
        default_factory=lambda: [
            "application/pdf",
            "image/jpeg",
            "image/png",
            "image/gif",
            "image/webp",
            "image/bmp",
            "image/tiff",
        ]
    )

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024


class RetentionSettings(BaseModel):
    """
    Placeholder for the document retention policy (still an open product decision).
    None keeps files until the user deletes them.
    """

    delete_source_after_days: int | None = None


class WorkerSettings(BaseModel):
    max_jobs: int = 10
    job_timeout_seconds: int = 300
    max_tries: int = 3


class GeminiSettings(BaseModel):
    """
    Gemini on Vertex AI, the fallback engine. Same model, prices and call
    settings as the base project. Enabled when a service-account key is given,
    either inline (GEMINI__CREDENTIALS_JSON) or as a file path.
    """

    project_id: str | None = None  # defaults to the key's project_id
    location: str = "us-central1"
    model: str = "gemini-3.5-flash-lite"
    credentials_json: SecretStr | None = None
    credentials_file: str | None = None
    input_token_cost_per_m: float = 0.30
    output_token_cost_per_m: float = 2.50
    timeout_seconds: float = 240.0

    @property
    def enabled(self) -> bool:
        return bool(self.credentials_json or self.credentials_file)


class InHouseEngineSettings(BaseModel):
    """
    The in-house OCR model, tried first when `url` is set. The request and
    response contract is in src/extraction/engines/inhouse.py.
    """

    url: str | None = None
    api_key: SecretStr | None = None
    timeout_seconds: float = 120.0
    # Below this mean field confidence the result is checked against the next engine.
    min_confidence: float = 0.8

    @property
    def enabled(self) -> bool:
        return bool(self.url)


class ExtractionSettings(BaseModel):
    # Engines in the order they are tried. Unconfigured engines are skipped.
    engine_order: list[str] = Field(default_factory=lambda: ["inhouse", "gemini"])
    # Confidence given to a value an engine returned when it reports none (Gemini).
    default_confidence: float = 0.85
    # QR scan: same render DPI as the base. None scans every page, like the base.
    qr_pdf_dpi: int = 300
    qr_max_pages: int | None = None
    # Delay of the "loadtest" canned engine (src/extraction/engines/canned.py).
    loadtest_delay_seconds: float = 0.5


class WebhookSettings(BaseModel):
    """Outbound webhooks to tenants' own endpoints (phase 5)."""

    timeout_seconds: float = 10.0
    # Delay before each retry; one attempt plus one retry per entry.
    retry_schedule_seconds: list[int] = Field(default_factory=lambda: [10, 60, 300, 1800, 7200, 21600])
    max_endpoints_per_tenant: int = 10
    # Refuse endpoints on private, loopback and link-local addresses (SSRF guard).
    # Only development and tests turn this off.
    allow_private_targets: bool = False
    # Plain http:// endpoints are refused in production.
    allow_http: bool = True


class PublicApiSettings(BaseModel):
    # Stored Idempotency-Key responses are replayed for this long.
    idempotency_ttl_hours: int = 24


class PlanSettings(BaseModel):
    """
    One plan. Names, prices and limits are product decisions: they live in
    config (BILLING__PLANS as JSON), never in code.
    """

    display_name: str
    # Extraction requests per billing period (one billable extraction run = one request). None is unlimited.
    monthly_requests: int | None = None
    # The Stripe Price a subscription to this plan uses. None: not sold through Checkout (free, enterprise).
    stripe_price_id: str | None = None


def _default_plans() -> dict[str, PlanSettings]:
    # Placeholders until pricing is decided.
    return {
        "free": PlanSettings(display_name="Free", monthly_requests=50),
        "starter": PlanSettings(display_name="Starter", monthly_requests=1000),
        "growth": PlanSettings(display_name="Growth", monthly_requests=10000),
    }


class BillingSettings(BaseModel):
    """Stripe billing and usage quotas (phase 6)."""

    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_api_base: str = "https://api.stripe.com"
    # Where Stripe sends the user back. {CHECKOUT_SESSION_ID} is filled in by Stripe.
    checkout_success_url: str = "http://localhost:3000/billing/success?session_id={CHECKOUT_SESSION_ID}"
    checkout_cancel_url: str = "http://localhost:3000/billing"
    portal_return_url: str = "http://localhost:3000/billing"
    plans: dict[str, PlanSettings] = Field(default_factory=_default_plans)
    default_plan: str = "free"
    # Refuse new extractions once a tenant's requests for the period would exceed the plan.
    enforce_quotas: bool = True

    @property
    def enabled(self) -> bool:
        return self.stripe_secret_key is not None

    def plan(self, name: str) -> PlanSettings:
        return self.plans.get(name) or self.plans[self.default_plan]

    def plan_for_price(self, price_id: str) -> str | None:
        return next((name for name, plan in self.plans.items() if plan.stripe_price_id == price_id), None)

    @model_validator(mode="after")
    def _default_exists(self) -> BillingSettings:
        if self.default_plan not in self.plans:
            raise ValueError(f"BILLING__DEFAULT_PLAN '{self.default_plan}' is not in BILLING__PLANS")
        return self


class SecuritySettings(BaseModel):
    """Encryption at rest (src/common/security/crypto.py). Generate a key with
    python -c "from src.common.security.crypto import generate_key; print(generate_key())"."""

    encryption_keys: dict[str, SecretStr] = Field(default_factory=dict)
    active_key_id: str | None = None


class MetricsSettings(BaseModel):
    enabled: bool = True
    # GET /metrics needs `Authorization: Bearer <token>` when set. Keep it off the public ingress either way.
    token: SecretStr | None = None
    # The worker serves its own metrics on this port (0 turns it off).
    worker_port: int = 9100


class AdminSettings(BaseModel):
    """Platform operators' API (/api/admin). Off unless a token is set."""

    token: SecretStr | None = None


_DEV_SECRET = "dev-only-change-me-dev-only-change-me"


class AuthSettings(BaseModel):
    # HS256 signing key for access tokens. Must be overridden outside development.
    jwt_secret: SecretStr = SecretStr(_DEV_SECRET)
    jwt_issuer: str = "extraction-platform"
    access_token_ttl_seconds: int = 15 * 60
    refresh_token_ttl_seconds: int = 30 * 24 * 3600
    # Server-side pepper mixed into API-key hashes (HMAC-SHA256).
    api_key_pepper: SecretStr = SecretStr(_DEV_SECRET)
    password_min_length: int = 10


class RateLimitSettings(BaseModel):
    enabled: bool = True
    # Fixed one-minute window per tenant, across dashboard and API-key calls.
    requests_per_minute: int = 600
    # Stricter window per client IP on login and signup, against password guessing.
    auth_requests_per_minute: int = 20


class Settings(BaseSettings):
    """Root settings. Nested groups are set with a double underscore, e.g. MONGO__URI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
        frozen=True,
    )

    app: AppSettings = Field(default_factory=AppSettings)
    mongo: MongoSettings = Field(default_factory=MongoSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    upload: UploadSettings = Field(default_factory=UploadSettings)
    retention: RetentionSettings = Field(default_factory=RetentionSettings)
    rate_limit: RateLimitSettings = Field(default_factory=RateLimitSettings)
    gemini: GeminiSettings = Field(default_factory=GeminiSettings)
    inhouse: InHouseEngineSettings = Field(default_factory=InHouseEngineSettings)
    extraction: ExtractionSettings = Field(default_factory=ExtractionSettings)
    webhooks: WebhookSettings = Field(default_factory=WebhookSettings)
    public_api: PublicApiSettings = Field(default_factory=PublicApiSettings)
    billing: BillingSettings = Field(default_factory=BillingSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    metrics: MetricsSettings = Field(default_factory=MetricsSettings)
    admin: AdminSettings = Field(default_factory=AdminSettings)

    @model_validator(mode="after")
    def _reject_dev_secrets_outside_development(self) -> Settings:
        if self.app.environment in (Environment.STAGING, Environment.PRODUCTION):
            for name, value in (
                ("AUTH__JWT_SECRET", self.auth.jwt_secret),
                ("AUTH__API_KEY_PEPPER", self.auth.api_key_pepper),
            ):
                secret = value.get_secret_value()
                if secret == _DEV_SECRET or len(secret) < 32:
                    raise ValueError(f"{name} must be set to a random value of at least 32 characters")
        if self.app.is_production and (self.webhooks.allow_private_targets or self.webhooks.allow_http):
            # Fail closed: production webhooks only go to public https endpoints.
            object.__setattr__(
                self, "webhooks", self.webhooks.model_copy(update={"allow_private_targets": False, "allow_http": False})
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings, read once."""
    return Settings()
