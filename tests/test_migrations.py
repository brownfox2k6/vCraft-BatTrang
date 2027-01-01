"""Integration tests for Alembic migration upgrade/downgrade lifecycle on PostgreSQL 19."""

import unicodedata
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _current_db_revision(database_url: str) -> str | None:
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection)
            return context.get_current_revision()
    finally:
        engine.dispose()


def _table_names(database_url: str) -> set[str]:
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            return set(inspect(connection).get_table_names())
    finally:
        engine.dispose()


def _column_names(database_url: str, table_name: str) -> set[str]:
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            return {column["name"] for column in inspect(connection).get_columns(table_name)}
    finally:
        engine.dispose()


def test_alembic_upgrade_downgrade_upgrade_cycle(
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    expected_head = ScriptDirectory.from_config(alembic_cfg).get_current_head()
    assert expected_head is not None
    booking_revision = ScriptDirectory.from_config(alembic_cfg).get_revision(
        "0016_create_workshop_visit_bookings"
    )
    assert booking_revision is not None
    assert booking_revision.down_revision == "0015_add_fold_vietnamese"

    expected_tables = {
        "users",
        "user_sessions",
        "login_attempts",
        "audit_logs",
        "media_assets",
        "workshop_applications",
        "workshops",
        "workshop_media",
        "categories",
        "products",
        "product_media",
        "community_posts",
        "production_batches",
        "batch_products",
        "batch_milestones",
        "workshop_visit_bookings",
    }

    command.upgrade(alembic_cfg, "head")
    assert _current_db_revision(test_database_url) == expected_head
    assert expected_tables.issubset(_table_names(test_database_url))
    assert "must_change_password" in _column_names(test_database_url, "users")
    assert {"resubmit_token_hash", "resubmit_expires_at"}.issubset(
        _column_names(test_database_url, "workshop_applications")
    )
    assert "csrf_token" in _column_names(test_database_url, "user_sessions")
    assert {
        "owner_user_id",
        "application_id",
        "slug",
        "cover_media_id",
        "is_verified",
        "is_active",
        "locked_reason",
        "locked_at",
    }.issubset(_column_names(test_database_url, "workshops"))
    assert {
        "workshop_id",
        "media_asset_id",
        "kind",
        "sort_order",
    }.issubset(_column_names(test_database_url, "workshop_media"))

    command.downgrade(alembic_cfg, "base")
    assert _current_db_revision(test_database_url) is None
    assert _table_names(test_database_url).isdisjoint(expected_tables)

    command.upgrade(alembic_cfg, "head")
    assert _current_db_revision(test_database_url) == expected_head
    assert expected_tables.issubset(_table_names(test_database_url))
    assert "csrf_token" in _column_names(test_database_url, "user_sessions")
    assert {
        "owner_user_id",
        "application_id",
        "slug",
        "cover_media_id",
        "is_verified",
        "is_active",
        "locked_reason",
        "locked_at",
    }.issubset(_column_names(test_database_url, "workshops"))
    assert {
        "workshop_id",
        "media_asset_id",
        "kind",
        "sort_order",
    }.issubset(_column_names(test_database_url, "workshop_media"))


def _fold_function_exists(database_url: str) -> bool:
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT to_regprocedure('fold_vietnamese(text)')")
            ).scalar_one()
            return result is not None
    finally:
        engine.dispose()


def _call_fold(database_url: str, value: str | None) -> str | None:
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            result: object = connection.execute(
                text("SELECT fold_vietnamese(:val)"),
                {"val": value},
            ).scalar_one()
            return result if isinstance(result, str) or result is None else str(result)
    finally:
        engine.dispose()


def test_fold_vietnamese_migration_lifecycle_and_behavior(
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))

    command.upgrade(alembic_cfg, "head")
    expected_head = ScriptDirectory.from_config(alembic_cfg).get_current_head()
    assert _current_db_revision(test_database_url) == expected_head
    assert _fold_function_exists(test_database_url) is True

    # Accent-, case-, and stroke-insensitive folding (including Đ/đ, Ơ/ơ, Ư/ư, Ụ/ụ, Ỳ/ỳ)
    assert _call_fold(test_database_url, "Xưởng An Gốm") == "xuong an gom"
    assert _call_fold(test_database_url, "Bình Hoa Men Lam") == "binh hoa men lam"
    assert _call_fold(test_database_url, "Đồ Thờ Đại Cát") == "do tho dai cat"
    assert _call_fold(test_database_url, "Lịch Cúp Điện") == "lich cup dien"
    assert _call_fold(test_database_url, "ỤụỦủỨứỪừỬửỮữỰựỲỳỴỵỶỷỸỹ") == "uuuuuuuuuuuuuuyyyyyyyy"

    # Every single Vietnamese NFC character folds to its exact ASCII base letter
    vi_chars = (
        "ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝàáâãèéêìíòóôõùúý"
        "ĂăĐđĨĩŨũƠơƯư"
        "ẠạẢảẤấẦầẨẩẪẫẬậẮắẰằẲẳẴẵẶặ"
        "ẸẹẺẻẼẽẾếỀềỂểỄễỆệ"
        "ỈỉỊị"
        "ỌọỎỏỐốỒồỔổỖỗỘộỚớỜờỞởỠỡỢợ"
        "ỤụỦủỨứỪừỬửỮữỰự"
        "ỲỳỴỵỶỷỸỹ"
    )
    expected_vi = "".join(
        "d" if ch in "Đđ" else unicodedata.normalize("NFD", ch)[0].lower() for ch in vi_chars
    )
    assert _call_fold(test_database_url, vi_chars) == expected_vi

    # macOS NFD decomposed input folds identically to NFC
    sample = "Xưởng An Gốm — Đại Cát — Bình hoa đồ thờ"
    nfd_sample = unicodedata.normalize("NFD", sample)
    assert _call_fold(test_database_url, nfd_sample) == "xuong an gom — dai cat — binh hoa do tho"

    # STRICT NULL handling and literal wildcard/escape passthrough
    assert _call_fold(test_database_url, None) is None
    assert _call_fold(test_database_url, "%_\\") == "%_\\"

    # Clean downgrade removes function, re-upgrade restores it
    command.downgrade(alembic_cfg, "0014_rfq_activity_logs")
    assert _current_db_revision(test_database_url) == "0014_rfq_activity_logs"
    assert _fold_function_exists(test_database_url) is False

    command.upgrade(alembic_cfg, "head")
    assert _current_db_revision(test_database_url) == expected_head
    assert _fold_function_exists(test_database_url) is True
    assert _call_fold(test_database_url, "Bát Tràng") == "bat trang"


def test_workshop_bank_and_product_stock_migration_lifecycle(
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    rev = ScriptDirectory.from_config(alembic_cfg).get_revision(
        "0017_add_workshop_bank_and_product_stock"
    )
    assert rev is not None
    assert rev.down_revision == "0016_create_workshop_visit_bookings"

    bank_cols = {"bank_bin", "bank_account_number", "bank_account_holder"}
    stock_cols = {"sale_enabled", "stock_quantity"}

    command.upgrade(alembic_cfg, "head")
    assert bank_cols.issubset(_column_names(test_database_url, "workshops"))
    assert stock_cols.issubset(_column_names(test_database_url, "products"))

    command.downgrade(alembic_cfg, "0016_create_workshop_visit_bookings")
    assert _current_db_revision(test_database_url) == "0016_create_workshop_visit_bookings"
    assert _column_names(test_database_url, "workshops").isdisjoint(bank_cols)
    assert _column_names(test_database_url, "products").isdisjoint(stock_cols)

    command.upgrade(alembic_cfg, "head")
    assert bank_cols.issubset(_column_names(test_database_url, "workshops"))
    assert stock_cols.issubset(_column_names(test_database_url, "products"))
