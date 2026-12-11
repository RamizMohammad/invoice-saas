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
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class StorageBackendKind(StrEnum):
    LOCAL = "local"
    PIXELVAULT = "pixelvault"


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


class DatabaseSettings(BaseModel):
    """
    PostgreSQL, as one connection string shared by both apps:

        DATABASE__URL=postgresql://user:password@host:5432/extraction?sslmode=require

    Special characters in the password must be percent-encoded (e.g. @ -> %40).
    Both apps use this one database. `search_path`, when set, keeps an app's tables in
    their own schema: the accounts app uses the `accounts` schema (its table names
    overlap the extraction service's, which stay in `public`). `database_name`, when
    set, replaces the database in the URL (tests use it).
    """

    url: SecretStr = SecretStr("postgresql://postgres:postgres@localhost:5432/extraction")
    database_name: str | None = None
    search_path: str | None = None
    pool_size: int = 10
    max_overflow: int = 10
    pool_timeout_seconds: float = 30.0
    connect_timeout_seconds: float = 5.0

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: SecretStr) -> SecretStr:
        scheme = make_url(value.get_secret_value()).get_backend_name()
        if scheme not in ("postgresql", "postgres"):
            raise ValueError("DATABASE__URL must start with postgresql://")
        return value

    def _parsed(self) -> URL:
        return make_url(self.url.get_secret_value())

    @property
    def host(self) -> str:
        return self._parsed().host or "localhost"

    @property
    def port(self) -> int:
        return self._parsed().port or 5432

    @property
    def name(self) -> str:
        return self.database_name or self._parsed().database or "postgres"

    def dsn(self, *, database: str | None = None) -> str:
        """Plain postgresql:// string (for asyncpg.connect), optionally for another database."""
        url = self._parsed().set(drivername="postgresql", database=database or self.name)
        return url.render_as_string(hide_password=False)

    def engine_url(self, *, database: str | None = None) -> URL:
        """SQLAlchemy URL on asyncpg. libpq's `sslmode` becomes asyncpg's `ssl`."""
        url = self._parsed()
        query = dict(url.query)
        if "sslmode" in query:
            query["ssl"] = query.pop("sslmode")
        return url.set(drivername="postgresql+asyncpg", database=database or self.name, query=query)


class RedisSettings(BaseModel):
    """
    Redis, for the job queue and the accounts app's rate limits, as one connection string:

        REDIS__URL=redis://user:password@host:6379/0      (rediss:// for TLS)
    """

    url: SecretStr = SecretStr("redis://localhost:6379/0")
    # arq queue the API publishes extraction jobs to and workers consume from.
    queue_name: str = "extraction:queue"

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: SecretStr) -> SecretStr:
        if urlsplit(value.get_secret_value()).scheme not in ("redis", "rediss"):
            raise ValueError("REDIS__URL must start with redis:// or rediss://")
        return value

    @property
    def host(self) -> str:
        return urlsplit(self.url.get_secret_value()).hostname or "localhost"

    @property
    def port(self) -> int:
        return urlsplit(self.url.get_secret_value()).port or 6379


class StorageSettings(BaseModel):
    backend: StorageBackendKind = StorageBackendKind.LOCAL
    # LOCAL backend: directory that holds objects.
    local_root: str = "./var/storage"
    # PIXELVAULT backend (github.com/RamizMohammad/PixelVault): files go to its /files API and the
    # key -> file_id map lives in the storage_objects table. See src/app/core/storage.py.
    pixelvault_url: str | None = None
    pixelvault_user_id: str = "bear-docs"
    pixelvault_timeout_seconds: float = 60.0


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
    Gemini on Vertex AI, the fallback when our model is down. Same model,
    prices and call settings as the base project. Enabled when a
    service-account key is given, inline (GEMINI__CREDENTIALS_JSON) or as a file path.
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


class LightOcrSettings(BaseModel):
    """
    The light-ocr sidecar (services/lightocr, github.com/arcships/light-ocr): reads the
    text and its position on each page. The extraction container turns that text into
    invoice fields with rules (src/extraction/rules/); Gemini runs when they fail.
    """

    url: str | None = None  # e.g. http://lightocr:3000
    timeout_seconds: float = 120.0
    # PDF pages are rendered at this DPI before OCR; 200 reads 8 pt print reliably.
    pdf_dpi: int = 200
    # Longer documents go straight to Gemini.
    max_pages: int = 15
    # Pages sent to the sidecar at once; match its QUEUE_CAPACITY.
    concurrency: int = 2
    # Below this mean OCR line confidence the scan is unreadable, and Gemini runs.
    min_ocr_confidence: float = 0.6

    @property
    def enabled(self) -> bool:
        return bool(self.url)


class EngineServiceSettings(BaseModel):
    """
    The extraction container (src/extraction/main.py), as seen from both sides.

    App container: `url` set, so jobs are sent to POST {url}/v1/extract and this
    process never loads an extraction engine.
    Extraction container: `key` is the shared secret callers must send as X-Engine-Key.
    """

    url: str | None = None  # e.g. http://extraction:8002
    key: SecretStr | None = None
    timeout_seconds: float = 600.0
    # Connection failures (the container restarting) are retried this many times, with backoff.
    connect_retries: int = 4
    # Extraction container: documents extracted at once; the rest wait their turn (QR scans are heavy).
    concurrency: int = 2

    @field_validator("key", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @property
    def remote(self) -> bool:
        return bool(self.url)


class ExtractionSettings(BaseModel):
    # Confidence given to a value the model returned when it reports none.
    default_confidence: float = 0.85
    # QR scan: same render DPI as the base. None scans every page, like the base.
    qr_pdf_dpi: int = 300
    qr_max_pages: int | None = None


class ApiSettings(BaseModel):
    # Static API key callers send as `X-API-Key`. Unset or empty: no key is checked (local development
    # only; staging and production refuse to start without one).
    key: SecretStr | None = None

    @field_validator("key", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        return None if value == "" else value


class SecuritySettings(BaseModel):
    """Encryption at rest (src/common/crypto.py). Generate a key with
    python -c "from src.common.crypto import generate_key; print(generate_key())"."""

    encryption_keys: dict[str, SecretStr] = Field(default_factory=dict)
    active_key_id: str | None = None


class Settings(BaseSettings):
    """Root settings. Nested groups are set with a double underscore, e.g. DATABASE__URL."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        # `KEY=` with no value means unset (the default), not an empty string.
        env_ignore_empty=True,
        extra="ignore",
        frozen=True,
    )

    app: AppSettings = Field(default_factory=AppSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)
    upload: UploadSettings = Field(default_factory=UploadSettings)
    retention: RetentionSettings = Field(default_factory=RetentionSettings)
    gemini: GeminiSettings = Field(default_factory=GeminiSettings)
    lightocr: LightOcrSettings = Field(default_factory=LightOcrSettings)
    engine: EngineServiceSettings = Field(default_factory=EngineServiceSettings)
    extraction: ExtractionSettings = Field(default_factory=ExtractionSettings)
    api: ApiSettings = Field(default_factory=ApiSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)

    @model_validator(mode="after")
    def _check_pixelvault(self) -> Settings:
        if self.storage.backend is StorageBackendKind.PIXELVAULT:
            if not self.storage.pixelvault_url:
                raise ValueError("STORAGE__PIXELVAULT_URL is required when STORAGE__BACKEND=pixelvault")
            # PixelVault's file API has no authentication, so it must only ever hold ciphertext.
            if self.app.environment in (Environment.STAGING, Environment.PRODUCTION) and not (
                self.security.encryption_keys and self.security.active_key_id
            ):
                raise ValueError(
                    "STORAGE__BACKEND=pixelvault needs SECURITY__ENCRYPTION_KEYS and SECURITY__ACTIVE_KEY_ID "
                    "outside development: PixelVault does not authenticate file downloads"
                )
        return self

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
