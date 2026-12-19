from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
ENV_FILES = (
    str(REPO_ROOT / ".env"),
    str(BACKEND_DIR / ".env"),
)


def normalize_neon_url(raw_url: str) -> str:
    """Convert a PostgreSQL URL for Psycopg 3 and enforce SSL (sslmode=require)."""
    url = raw_url.strip()
    if not url:
        raise ValueError("Database URL must not be empty.")

    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    elif not url.startswith("postgresql+psycopg://"):
        raise ValueError("Unsupported database URL scheme; expected postgresql://.")

    parsed = urlparse(url)
    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if query_params.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
        query_params["sslmode"] = "require"

    rebuilt_query = urlencode(query_params)
    return urlunparse(parsed._replace(query=rebuilt_query))


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILES,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    env: str = Field(default="", alias="ENV")
    app_name: str = Field(default="Smart Fintech Agent", alias="APP_NAME")
    app_env: str = Field(default="", alias="APP_ENV")
    debug: bool = Field(default=False, alias="DEBUG")

    database_url: str = Field(default="", alias="DATABASE_URL")
    database_url_direct: str = Field(default="", alias="DATABASE_URL_DIRECT")
    database_url_test: str = Field(default="", alias="DATABASE_URL_TEST")

    # Authentication & security settings
    jwt_secret: str = Field(
        default="",
        validation_alias=AliasChoices("JWT_SECRET", "JWT_SECRET_KEY"),
    )
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(
        default=15,
        ge=1,
        le=1440,
        alias="ACCESS_TOKEN_EXPIRE_MINUTES",
    )
    refresh_token_expire_days: int = Field(
        default=7,
        ge=1,
        le=90,
        alias="REFRESH_TOKEN_EXPIRE_DAYS",
    )

    # CORS & cookie settings
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        alias="CORS_ORIGINS",
    )
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    cookie_samesite: Literal["lax", "none", "strict"] = Field(
        default="lax",
        alias="COOKIE_SAMESITE",
    )

    # Dev-only seed demo user password
    demo_user_password: str = Field(default="", alias="DEMO_USER_PASSWORD")

    # Gemini AI Agent settings (optional; agent falls back deterministically if unset)
    gemini_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_KEY"),
    )
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")
    tavily_api_key: str = Field(default="", alias="TAVILY_API_KEY")

    # Statement upload settings
    max_upload_mb: int = Field(default=5, ge=1, le=50, alias="MAX_UPLOAD_MB")
    max_upload_rows: int = Field(default=20000, ge=1, le=100000, alias="MAX_UPLOAD_ROWS")
    upload_dir: str = Field(default="uploads", alias="UPLOAD_DIR")

    # Optional SMTP & Twilio Notification settings (in-app alerts always enabled)
    smtp_host: str = Field(default="smtp.gmail.com", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_username: str = Field(default="", alias="SMTP_USERNAME")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_from_email: str = Field(default="", alias="SMTP_FROM_EMAIL")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")

    twilio_account_sid: str = Field(default="", alias="TWILIO_ACCOUNT_SID")
    twilio_auth_token: str = Field(default="", alias="TWILIO_AUTH_TOKEN")
    twilio_phone_number: str = Field(default="", alias="TWILIO_PHONE_NUMBER")
    twilio_whatsapp_number: str = Field(default="", alias="TWILIO_WHATSAPP_NUMBER")

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def resolved_upload_dir(self) -> Path:
        path = Path(self.upload_dir)
        return path if path.is_absolute() else BACKEND_DIR / path

    @model_validator(mode="after")
    def _validate_security_settings(self) -> "Settings":
        if len(self.jwt_secret.strip()) < 32:
            raise ValueError("JWT_SECRET must be configured and at least 32 characters long.")
        if self.jwt_algorithm != "HS256":
            raise ValueError("JWT_ALGORITHM must be pinned to 'HS256'.")
        origins = self.cors_origins_list
        if not origins or "*" in origins:
            raise ValueError("CORS_ORIGINS must specify explicit origins and never '*'.")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def sqlalchemy_database_url(self) -> str:
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is not configured.")
        return normalize_neon_url(self.database_url)

    @property
    def sqlalchemy_direct_url(self) -> str:
        if not self.database_url_direct:
            raise RuntimeError(
                "DATABASE_URL_DIRECT is not configured. Alembic requires the direct (non-pooled) Neon URL."
            )
        return normalize_neon_url(self.database_url_direct)

    @property
    def sqlalchemy_test_url(self) -> str:
        if not self.database_url_test:
            raise RuntimeError("DATABASE_URL_TEST is not configured.")
        return normalize_neon_url(self.database_url_test)

    @property
    def has_smtp_configured(self) -> bool:
        return bool(self.smtp_host.strip() and self.smtp_username.strip() and self.smtp_password.strip())

    @property
    def has_twilio_sms_configured(self) -> bool:
        return bool(
            self.twilio_account_sid.strip()
            and self.twilio_auth_token.strip()
            and self.twilio_phone_number.strip()
        )

    @property
    def has_twilio_whatsapp_configured(self) -> bool:
        return bool(
            self.twilio_account_sid.strip()
            and self.twilio_auth_token.strip()
            and self.twilio_whatsapp_number.strip()
        )

    def __repr__(self) -> str:
        return (
            f"Settings(app_name={self.app_name!r}, env={self.env!r}, "
            f"has_database_url={bool(self.database_url)}, "
            f"has_direct_url={bool(self.database_url_direct)}, "
            f"has_test_url={bool(self.database_url_test)}, "
            f"has_jwt_secret={bool(self.jwt_secret)}, "
            f"has_gemini_api_key={bool(self.gemini_api_key)}, "
            f"has_smtp={self.has_smtp_configured})"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
