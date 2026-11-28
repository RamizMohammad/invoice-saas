"""
Typed application settings.

Every setting is read once from the environment (and `.env` in development)
into one immutable object. Modules take what they need from `get_settings()`
instead of calling `os.getenv` at import time, so tests can build a Settings
object directly and nothing reads the environment behind their back.

Groups mirror the infrastructure they configure. Nothing here is specific to
one client.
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


class ApiSettings(BaseModel):
    # Static API key callers send as `X-API-Key`. Unset: no key is checked (local development only;
    # staging and production refuse to start without one).
    key: SecretStr | None = None
    # Stored Idempotency-Key responses are replayed for this long.
    idempotency_ttl_hours: int = 24


class SecuritySettings(BaseModel):
    """Encryption at rest (src/common/security/crypto.py). Generate a key with
    python -c "from src.common.security.crypto import generate_key; print(generate_key())"."""

    encryption_keys: dict[str, SecretStr] = Field(default_factory=dict)
    active_key_id: str | None = None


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
    upload: UploadSettings = Field(default_factory=UploadSettings)
    retention: RetentionSettings = Field(default_factory=RetentionSettings)
    gemini: GeminiSettings = Field(default_factory=GeminiSettings)
    inhouse: InHouseEngineSettings = Field(default_factory=InHouseEngineSettings)
    extraction: ExtractionSettings = Field(default_factory=ExtractionSettings)
    api: ApiSettings = Field(default_factory=ApiSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)

    @model_validator(mode="after")
    def _require_api_key_outside_development(self) -> Settings:
        if self.app.environment in (Environment.STAGING, Environment.PRODUCTION):
            key = self.api.key.get_secret_value() if self.api.key else ""
            if len(key) < 32:
                raise ValueError("API__KEY must be set to a random value of at least 32 characters")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings, read once."""
    return Settings()
