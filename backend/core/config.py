from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_WEAK_SECRET_VALUES = {
    "",
    "secret",
    "supersecretkey",
    "super-secret-reset-key",
    "changeme",
    "change-me",
    "default",
    "password",
}


def _is_placeholder(value: Optional[str]) -> bool:
    if not value:
        return True
    cleaned = value.strip()
    lower = cleaned.lower()
    if lower in _WEAK_SECRET_VALUES:
        return True
    if lower.startswith("your-") or lower.startswith("your_"):
        return True
    return False


def _parse_csv_or_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            import json

            parsed = json.loads(stripped)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in stripped.split(",") if item.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError("Expected comma-separated string or list of strings")


class ConfigurationError(RuntimeError):
    """Raised when required application configuration is missing or invalid."""


class Settings(BaseSettings):
    """Centralized, validated configuration for the PlanNex backend."""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent.parent / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )

    # Environment & logging
    app_env: Literal["development", "testing", "production"] = Field(
        default="development", alias="APP_ENV"
    )
    app_name: str = Field(default="PlanNex API", alias="APP_NAME")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # MongoDB
    database_url: Optional[str] = Field(default=None, alias="DATABASE_URL")
    database_name: str = Field(default="task_manager", alias="DATABASE_NAME")
    mongodb_tls: Optional[bool] = Field(default=None, alias="MONGODB_TLS")
    mongodb_tls_allow_invalid_certificates: bool = Field(
        default=False, alias="MONGODB_TLS_ALLOW_INVALID_CERTIFICATES"
    )
    mongodb_connect_timeout_ms: int = Field(
        default=5000, ge=500, le=60000, alias="MONGODB_CONNECT_TIMEOUT_MS"
    )
    mongodb_server_selection_timeout_ms: int = Field(
        default=5000, ge=500, le=60000, alias="MONGODB_SERVER_SELECTION_TIMEOUT_MS"
    )
    mongodb_max_pool_size: int = Field(default=50, ge=1, le=500, alias="MONGODB_MAX_POOL_SIZE")
    mongodb_min_pool_size: int = Field(default=0, ge=0, le=100, alias="MONGODB_MIN_POOL_SIZE")

    # JWT & tokens
    jwt_secret_key: Optional[str] = Field(default=None, alias="JWT_SECRET_KEY")
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_issuer: str = Field(default="plannex-api", alias="JWT_ISSUER")
    jwt_audience: str = Field(default="plannex-clients", alias="JWT_AUDIENCE")
    access_token_expire_minutes: int = Field(
        default=30, ge=1, le=1440, alias="ACCESS_TOKEN_EXPIRE_MINUTES"
    )
    refresh_token_expire_days: int = Field(default=14, ge=1, le=90, alias="REFRESH_TOKEN_EXPIRE_DAYS")
    password_reset_token_expire_minutes: int = Field(
        default=15, ge=5, le=120, alias="PASSWORD_RESET_TOKEN_EXPIRE_MINUTES"
    )
    email_verification_token_expire_hours: int = Field(
        default=24, ge=1, le=168, alias="EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS"
    )
    oauth_state_expire_seconds: int = Field(
        default=600, ge=60, le=1800, alias="OAUTH_STATE_EXPIRE_SECONDS"
    )
    oauth_handoff_expire_seconds: int = Field(
        default=120, ge=30, le=600, alias="OAUTH_HANDOFF_EXPIRE_SECONDS"
    )
    ws_ticket_expire_seconds: int = Field(default=60, ge=10, le=300, alias="WS_TICKET_EXPIRE_SECONDS")

    # Google OAuth
    google_oauth_enabled: bool = Field(default=True, alias="GOOGLE_OAUTH_ENABLED")
    google_client_id: Optional[str] = Field(default=None, alias="GOOGLE_CLIENT_ID")
    google_client_secret: Optional[str] = Field(default=None, alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: Optional[str] = Field(default=None, alias="GOOGLE_REDIRECT_URI")
    google_mobile_client_ids: Annotated[list[str], NoDecode] = Field(
        default_factory=list, alias="GOOGLE_MOBILE_CLIENT_IDS"
    )

    # Origins, URLs, CORS
    frontend_url: str = Field(default="http://localhost:3000", alias="FRONTEND_URL")
    public_base_url: str = Field(default="http://127.0.0.1:8000", alias="PUBLIC_BASE_URL")
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
        ],
        alias="CORS_ALLOWED_ORIGINS",
    )
    allowed_auth_callback_urls: Annotated[list[str], NoDecode] = Field(
        default_factory=list, alias="ALLOWED_AUTH_CALLBACK_URLS"
    )

    # Email / SMTP
    email_enabled: bool = Field(default=False, alias="EMAIL_ENABLED")
    smtp_host: Optional[str] = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=1025, ge=1, le=65535, alias="SMTP_PORT")
    smtp_username: Optional[str] = Field(default=None, alias="SMTP_USERNAME")
    smtp_password: Optional[str] = Field(default=None, alias="SMTP_PASSWORD")
    smtp_use_tls: bool = Field(default=False, alias="SMTP_USE_TLS")
    smtp_starttls: bool = Field(default=False, alias="SMTP_STARTTLS")
    smtp_from_email: str = Field(default="no-reply@plannex.local", alias="SMTP_FROM_EMAIL")
    smtp_from_name: str = Field(default="PlanNex", alias="SMTP_FROM_NAME")
    smtp_timeout_seconds: float = Field(default=10.0, gt=0.0, le=60.0, alias="SMTP_TIMEOUT_SECONDS")

    # Profile picture storage
    upload_dir: Path = Field(default=Path("uploads"), alias="UPLOAD_DIR")
    max_upload_size_bytes: int = Field(
        default=5 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024, alias="MAX_UPLOAD_SIZE_BYTES"
    )
    max_image_width: int = Field(default=4096, ge=64, le=10000, alias="MAX_IMAGE_WIDTH")
    max_image_height: int = Field(default=4096, ge=64, le=10000, alias="MAX_IMAGE_HEIGHT")
    max_image_pixels: int = Field(default=25_000_000, ge=10000, alias="MAX_IMAGE_PIXELS")

    # Deadlines & alerts
    deadline_timezone: str = Field(default="UTC", alias="DEADLINE_TIMEZONE")
    alert_scheduler_enabled: bool = Field(default=True, alias="ALERT_SCHEDULER_ENABLED")
    alert_scheduler_interval_seconds: int = Field(
        default=300, ge=10, le=86400, alias="ALERT_SCHEDULER_INTERVAL_SECONDS"
    )

    # WebSockets
    ws_max_connections_per_user: int = Field(default=5, ge=1, le=50, alias="WS_MAX_CONNECTIONS_PER_USER")
    ws_max_message_bytes: int = Field(default=4096, ge=128, le=65536, alias="WS_MAX_MESSAGE_BYTES")
    ws_idle_timeout_seconds: int = Field(default=300, ge=30, le=3600, alias="WS_IDLE_TIMEOUT_SECONDS")
    ws_session_recheck_seconds: int = Field(default=30, ge=5, le=600, alias="WS_SESSION_RECHECK_SECONDS")

    # Cookie policy
    cookie_samesite: Literal["lax", "strict", "none"] = Field(default="lax", alias="COOKIE_SAMESITE")
    cookie_secure: Optional[bool] = Field(default=None, alias="COOKIE_SECURE")

    # Rate limiting & proxy
    rate_limit_enabled: bool = Field(default=True, alias="RATE_LIMIT_ENABLED")
    rate_limit_backend: Literal["memory", "mongodb"] = Field(
        default="memory", alias="RATE_LIMIT_BACKEND"
    )
    trust_proxy_headers: bool = Field(default=False, alias="TRUST_PROXY_HEADERS")

    # Security policy
    require_email_verification_on_login: bool = Field(
        default=True, alias="REQUIRE_EMAIL_VERIFICATION_ON_LOGIN"
    )
    ephemeral_secret_generated: bool = Field(default=False, exclude=True)

    @field_validator("mongodb_tls", "cookie_secure", mode="before")
    @classmethod
    def _empty_optional_bool(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "cors_allowed_origins", "allowed_auth_callback_urls", "google_mobile_client_ids", mode="before"
    )
    @classmethod
    def _parse_lists(cls, value: Any) -> list[str]:
        return _parse_csv_or_list(value)

    @field_validator("frontend_url", "public_base_url", mode="before")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return str(value).strip().rstrip("/")

    @field_validator("deadline_timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid timezone: {value}") from exc
        return value

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        upper = value.upper().strip()
        if upper not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"Unsupported LOG_LEVEL: {value}")
        return upper

    @model_validator(mode="after")
    def _finalize_and_validate(self) -> Settings:
        # Support legacy SECRET_KEY env var only when JWT_SECRET_KEY is not explicitly provided
        if not self.jwt_secret_key:
            legacy_secret = os.getenv("SECRET_KEY")
            if legacy_secret:
                self.jwt_secret_key = legacy_secret

        if self.jwt_secret_key is not None:
            self.jwt_secret_key = self.jwt_secret_key.strip()

        if self.app_env == "production":
            if not self.database_url or not self.database_url.strip():
                raise ConfigurationError("DATABASE_URL is required in production.")
            if not self.jwt_secret_key or _is_placeholder(self.jwt_secret_key):
                raise ConfigurationError(
                    "JWT_SECRET_KEY must be configured with a strong non-placeholder secret in production."
                )
            if len(self.jwt_secret_key) < 32:
                raise ConfigurationError(
                    "JWT_SECRET_KEY must be at least 32 characters long in production."
                )
            if not self.cors_allowed_origins or "*" in self.cors_allowed_origins:
                raise ConfigurationError(
                    "CORS_ALLOWED_ORIGINS must specify explicit origins (wildcard '*' is forbidden)."
                )
            if not self.frontend_url.startswith(("http://", "https://")):
                raise ConfigurationError("FRONTEND_URL must be a valid HTTP/HTTPS URL.")
            if not self.public_base_url.startswith(("http://", "https://")):
                raise ConfigurationError("PUBLIC_BASE_URL must be a valid HTTP/HTTPS URL.")
        else:
            if not self.jwt_secret_key:
                # Never fall back to a predictable static secret; generate an ephemeral CSPRNG key in non-prod
                self.jwt_secret_key = secrets.token_urlsafe(48)
                self.ephemeral_secret_generated = True
            elif _is_placeholder(self.jwt_secret_key):
                raise ConfigurationError("JWT_SECRET_KEY cannot be a predictable placeholder value.")
            if "*" in self.cors_allowed_origins:
                raise ConfigurationError(
                    "Wildcard '*' in CORS_ALLOWED_ORIGINS cannot be combined with allow_credentials=True."
                )

        if not self.upload_dir.is_absolute():
            backend_root = Path(__file__).resolve().parent.parent
            self.upload_dir = (backend_root / self.upload_dir).resolve()

        if not self.google_redirect_uri:
            self.google_redirect_uri = f"{self.public_base_url}/auth/google/callback"

        if not self.allowed_auth_callback_urls:
            self.allowed_auth_callback_urls = [f"{self.frontend_url}/auth/callback"]

        if self.email_enabled and not (self.smtp_host and self.smtp_host.strip()):
            raise ConfigurationError("SMTP_HOST must be set when EMAIL_ENABLED=true.")

        if self.smtp_use_tls and self.smtp_starttls:
            raise ConfigurationError("SMTP_USE_TLS and SMTP_STARTTLS cannot both be enabled.")

        if self.mongodb_min_pool_size > self.mongodb_max_pool_size:
            raise ConfigurationError("MONGODB_MIN_POOL_SIZE cannot exceed MONGODB_MAX_POOL_SIZE.")

        if self.cookie_samesite == "none" and self.cookie_secure is False:
            raise ConfigurationError("COOKIE_SAMESITE=none requires COOKIE_SECURE=true.")

        if (
            self.app_env == "production"
            and self.cookie_samesite == "none"
            and not self.public_base_url.startswith("https://")
        ):
            raise ConfigurationError(
                "COOKIE_SAMESITE=none in production requires an HTTPS PUBLIC_BASE_URL."
            )

        return self

    @property
    def effective_cookie_secure(self) -> bool:
        """Return whether auth cookies must set the Secure attribute."""
        if self.cookie_secure is not None:
            return bool(self.cookie_secure)
        return self.app_env == "production" or self.cookie_samesite == "none"

    @property
    def is_google_oauth_configured(self) -> bool:
        if not self.google_oauth_enabled:
            return False
        cid = (self.google_client_id or "").strip()
        csec = (self.google_client_secret or "").strip()
        return bool(
            cid and not _is_placeholder(cid) and len(cid) > 10 and csec and not _is_placeholder(csec)
        )

    @property
    def is_email_configured(self) -> bool:
        return bool(self.email_enabled and self.smtp_host and self.smtp_host.strip())

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.deadline_timezone)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings loaded from environment / .env."""
    return Settings()
