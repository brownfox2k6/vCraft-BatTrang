"""Application settings loaded from environment variables."""

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings shared across layers."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "vCraft Bat Trang"
    debug: bool = True
    public_base_url: str = "http://localhost:8000"

    @field_validator("public_base_url")
    @classmethod
    def _normalize_public_base_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        return cleaned or "http://localhost:8000"

    database_url: str = "postgresql+psycopg://vcraft:vcraft@localhost:5432/vcraft"
    session_cookie_name: str = "vcraft_session"
    session_ttl_seconds: int = 60 * 60 * 24 * 7
    session_cookie_secure: bool = False
    csrf_cookie_name: str = "vcraft_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    csrf_form_field: str = "_csrf_token"
    media_root: str = "storage/media"
    rfq_attachment_root: str = "storage/rfq_attachments"
    media_max_bytes: int = 10 * 1024 * 1024
    media_max_files_per_request: int = 10
    public_media_rate_limit_max_uploads: int = 20
    public_media_rate_limit_window_seconds: int = 60 * 15
    login_rate_limit_max_attempts: int = 5
    register_rate_limit_max_attempts: int = Field(default=10, ge=1)
    register_rate_limit_window_seconds: int = Field(default=600, ge=1)
    application_rate_limit_max_attempts: int = Field(default=15, ge=1)
    application_rate_limit_window_seconds: int = Field(default=600, ge=1)
    upload_rate_limit_max_attempts: int = Field(default=40, ge=1)
    upload_rate_limit_window_seconds: int = Field(default=300, ge=1)
    rfq_rate_limit_max_attempts: int = Field(default=20, ge=1)
    rfq_rate_limit_window_seconds: int = Field(default=600, ge=1)
    booking_rate_limit_max_attempts: int = Field(default=15, ge=1)
    booking_rate_limit_window_seconds: int = Field(default=600, ge=1)
    password_rate_limit_max_attempts: int = Field(default=10, ge=1)
    password_rate_limit_window_seconds: int = Field(default=600, ge=1)
    login_rate_limit_window_seconds: int = 60 * 15
