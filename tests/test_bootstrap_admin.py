"""Integration tests for idempotent production Admin bootstrap script."""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.models.auth import User, UserRole
from scripts.bootstrap_admin import bootstrap_admin_account
from tests.conftest import ClientFactory


def test_bootstrap_admin_creates_first_admin_and_skips_if_already_present(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    result_first = bootstrap_admin_account(
        database_url=clean_auth_db,
        email="  Admin@BatTrang.VN ",
        password="AdminPassword1",
        full_name="Ban Quản lý Làng gốm",
    )
    assert result_first == "created"

    with make_client() as client:
        login_resp = client.post(
            "/api/auth/login",
            json={"email": "admin@battrang.vn", "password": "AdminPassword1"},
        )
        assert login_resp.status_code == 200, login_resp.text
        assert login_resp.json()["data"]["user"]["role"] == "admin"

    # Re-running (even with different email/password) must skip idempotently.
    result_second = bootstrap_admin_account(
        database_url=clean_auth_db,
        email="second-admin@battrang.vn",
        password="OtherPassword1",
        full_name="Other Admin",
    )
    assert result_second == "skipped_exists"

    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            admins = db.scalars(select(User).where(User.role == UserRole.ADMIN.value)).all()
            assert len(admins) == 1
            assert admins[0].email == "admin@battrang.vn"
    finally:
        engine.dispose()


def test_bootstrap_admin_skips_when_unconfigured_and_validates_inputs(
    clean_auth_db: str,
) -> None:
    assert (
        bootstrap_admin_account(
            database_url=clean_auth_db,
            email=None,
            password="AdminPassword1",
        )
        == "skipped_unconfigured"
    )
    assert (
        bootstrap_admin_account(
            database_url=clean_auth_db,
            email="admin@battrang.vn",
            password="   ",
        )
        == "skipped_unconfigured"
    )

    with pytest.raises(ValueError, match="EMAIL"):
        bootstrap_admin_account(
            database_url=clean_auth_db,
            email="not-an-email",
            password="AdminPassword1",
        )

    with pytest.raises(ValueError, match="PASSWORD"):
        bootstrap_admin_account(
            database_url=clean_auth_db,
            email="admin@battrang.vn",
            password="short",
        )

    # Reject if the email already belongs to a non-admin user.
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            db.add(
                User(
                    email="buyer@battrang.vn",
                    full_name="Buyer",
                    password_hash=Argon2PasswordHasher().hash("BuyerPassword1"),
                    role=UserRole.BUYER.value,
                    is_active=True,
                )
            )
            db.commit()
    finally:
        engine.dispose()

    with pytest.raises(ValueError, match="already"):
        bootstrap_admin_account(
            database_url=clean_auth_db,
            email="buyer@battrang.vn",
            password="AdminPassword1",
        )
