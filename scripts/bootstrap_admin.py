"""Idempotent CLI helper creating the initial Management Board (Admin) account on deploy."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.security import Argon2PasswordHasher, validate_password_strength  # noqa: E402
from app.models.auth import User, UserRole  # noqa: E402

BootstrapResult = Literal["created", "skipped_exists", "skipped_unconfigured"]
_DEFAULT_ADMIN_NAME = "Ban Quản lý vCraft Bát Tràng"


class _BootstrapSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://vcraft:vcraft@localhost:5432/vcraft"
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
    bootstrap_admin_name: str = _DEFAULT_ADMIN_NAME


def bootstrap_admin_account(
    *,
    database_url: str,
    email: str | None,
    password: str | None,
    full_name: str | None = None,
) -> BootstrapResult:
    """Create the initial Admin user once if no Admin exists and credentials are configured."""
    engine = create_engine(database_url)
    try:
        with Session(engine) as db:
            existing_admin_id = db.scalar(
                select(User.id).where(User.role == UserRole.ADMIN.value).limit(1)
            )
            if existing_admin_id is not None:
                return "skipped_exists"

            raw_email = (email or "").strip()
            raw_password = password or ""
            if not raw_email or not raw_password.strip():
                return "skipped_unconfigured"

            try:
                normalized_email = validate_email(raw_email, check_deliverability=False).normalized
                normalized_email = normalized_email.lower()
            except EmailNotValidError as exc:
                raise ValueError("Invalid BOOTSTRAP_ADMIN_EMAIL address.") from exc

            pw_error = validate_password_strength(raw_password)
            if pw_error is not None:
                raise ValueError(f"Weak BOOTSTRAP_ADMIN_PASSWORD ({pw_error}).")

            existing_user = db.scalar(select(User.id).where(User.email == normalized_email))
            if existing_user is not None:
                raise ValueError("BOOTSTRAP_ADMIN_EMAIL already belongs to a non-admin account.")

            cleaned_name = " ".join((full_name or "").split())[:120] or _DEFAULT_ADMIN_NAME
            password_hash = Argon2PasswordHasher().hash(raw_password)

            db.add(
                User(
                    email=normalized_email,
                    full_name=cleaned_name,
                    password_hash=password_hash,
                    role=UserRole.ADMIN.value,
                    is_active=True,
                )
            )
            db.commit()
            return "created"
    finally:
        engine.dispose()


def main() -> int:
    """CLI entrypoint executed during deployment after database migrations."""
    settings = _BootstrapSettings()
    result = bootstrap_admin_account(
        database_url=settings.database_url,
        email=settings.bootstrap_admin_email,
        password=settings.bootstrap_admin_password,
        full_name=settings.bootstrap_admin_name,
    )
    print(f"Admin bootstrap status: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
