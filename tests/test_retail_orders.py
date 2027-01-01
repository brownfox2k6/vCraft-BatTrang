"""Tests for Issue #99: retail orders, VietQR checkout, FOR UPDATE locking, and 3-role flows."""

from __future__ import annotations

import io
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.models.auth import User, UserRole
from app.models.batch import BatchType, ProductionBatch
from app.models.product import DEFAULT_CATEGORIES, Product
from app.models.workshop import Workshop
from tests.conftest import ClientFactory

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _alembic_config() -> Config:
    return Config(str(PROJECT_ROOT / "alembic.ini"))


def _seed_user(
    db_url: str,
    *,
    email: str,
    role: UserRole,
    password: str,
    full_name: str | None = None,
) -> uuid.UUID:
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            user = User(
                email=email,
                full_name=full_name or f"{role.value} test user",
                password_hash=Argon2PasswordHasher().hash(password),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.commit()
            return user.id
    finally:
        engine.dispose()


def _seed_workshop_product(
    db_url: str,
    *,
    email: str,
    password: str = "ArtisanPassword1",
    workshop_slug: str,
    workshop_name: str,
    product_slug: str,
    product_name: str,
    price_vnd: int = 400_000,
    stock_quantity: int = 10,
    sale_enabled: bool = True,
    is_published: bool = True,
    bank_bin: str | None = None,
    bank_account_number: str | None = None,
    bank_account_holder: str | None = None,
    batch_code: str | None = None,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID | None]:
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            artisan = User(
                email=email,
                full_name=f"Artisan {workshop_name}",
                password_hash=Argon2PasswordHasher().hash(password),
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add(artisan)
            db.flush()

            workshop = Workshop(
                owner_user_id=artisan.id,
                slug=workshop_slug,
                name_vi=workshop_name,
                name_en=f"{workshop_name} EN",
                artisan_name="Nghệ nhân Kiểm Thử",
                phone="0912345678",
                address_vi="Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Lịch sử làm gốm lâu đời tại Bát Tràng.",
                opening_hours="08:00 - 17:30",
                is_verified=True,
                is_active=True,
                is_open_now=True,
                bank_bin=bank_bin,
                bank_account_number=bank_account_number,
                bank_account_holder=bank_account_holder,
            )
            db.add(workshop)
            db.flush()

            product = Product(
                workshop_id=workshop.id,
                category_id=DEFAULT_CATEGORIES[0][0],
                slug=product_slug,
                name_vi=product_name,
                name_en=f"{product_name} EN",
                description_vi="Mô tả chi tiết tác phẩm gốm thủ công Bát Tràng.",
                glaze_type="men_lam",
                price_vnd=price_vnd,
                is_published=is_published,
                sale_enabled=sale_enabled,
                stock_quantity=stock_quantity,
            )
            db.add(product)
            db.flush()

            batch_id: uuid.UUID | None = None
            if batch_code is not None:
                batch = ProductionBatch(
                    batch_code=batch_code,
                    workshop_id=workshop.id,
                    batch_type=BatchType.EXHIBITION.value,
                    title_vi=f"Lô gốm {batch_code}",
                    title_en=f"Batch {batch_code}",
                    quantity=20,
                    completed_quantity=10,
                )
                db.add(batch)
                db.flush()
                batch_id = batch.id

            db.commit()
            return artisan.id, workshop.id, product.id, batch_id
    finally:
        engine.dispose()


def test_migration_0018_upgrade_downgrade_upgrade_cycle(test_database_url: str) -> None:
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    cfg = _alembic_config()
    engine = create_engine(test_database_url)
    try:
        command.upgrade(cfg, "head")
        tables_up = set(inspect(engine).get_table_names())
        assert {"retail_orders", "retail_order_items"}.issubset(tables_up)

        command.downgrade(cfg, "0017_add_workshop_bank_and_product_stock")
        tables_down = set(inspect(engine).get_table_names())
        assert not ({"retail_orders", "retail_order_items"} & tables_down)
    finally:
        command.upgrade(cfg, "head")
        tables_final = set(inspect(engine).get_table_names())
        engine.dispose()
        monkeypatch.undo()

    assert {"retail_orders", "retail_order_items"}.issubset(tables_final)


def test_retail_order_schema_constraints_and_cascades(clean_auth_db: str) -> None:
    buyer_id = _seed_user(
        clean_auth_db,
        email="seam1-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _artisan_id, workshop_id, product_id, batch_id = _seed_workshop_product(
        clean_auth_db,
        email="seam1-artisan@battrang.vn",
        workshop_slug="xuong-order-seam1",
        workshop_name="Xưởng Order Seam 1",
        product_slug="sp-order-seam1",
        product_name="Bình gốm Seam 1",
        batch_code="BT-S1-001",
    )
    assert batch_id is not None

    engine = create_engine(clean_auth_db)
    try:
        order_id = uuid.uuid4()
        item_id = uuid.uuid4()
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO retail_orders "
                    "(id, order_code, idempotency_key, buyer_user_id, workshop_id, "
                    "recipient_name, recipient_phone, shipping_address, payment_method, "
                    "subtotal_vnd, shipping_fee_vnd, total_vnd) "
                    "VALUES (:id, 'DH-2027-0001', 'idem-1', :buyer, :ws, 'Nguyễn A', "
                    "'0912345678', 'Xã Bát Tràng, Thành phố Hà Nội', 'cod', 400000, 30000, 430000)"
                ),
                {"id": order_id, "buyer": buyer_id, "ws": workshop_id},
            )
            conn.execute(
                text(
                    "INSERT INTO retail_order_items "
                    "(id, order_id, product_id, batch_id, product_name_snapshot_vi, "
                    "unit_price_vnd, quantity, line_total_vnd) "
                    "VALUES (:id, :oid, :pid, :bid, 'Bình gốm Seam 1', 400000, 1, 400000)"
                ),
                {"id": item_id, "oid": order_id, "pid": product_id, "bid": batch_id},
            )

        # Unique (buyer_user_id, idempotency_key, workshop_id)
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO retail_orders "
                    "(id, order_code, idempotency_key, buyer_user_id, workshop_id, "
                    "recipient_name, recipient_phone, shipping_address, payment_method, "
                    "subtotal_vnd, shipping_fee_vnd, total_vnd) "
                    "VALUES (:id, 'DH-2027-0002', 'idem-1', :buyer, :ws, 'Nguyễn A', "
                    "'0912345678', 'Xã Bát Tràng, Thành phố Hà Nội', 'cod', 400000, 30000, 430000)"
                ),
                {"id": uuid.uuid4(), "buyer": buyer_id, "ws": workshop_id},
            )

        # Bad status / payment_method / totals violate CHECK constraints
        for sql in (
            "UPDATE retail_orders SET payment_method = 'crypto' WHERE id = :id",
            "UPDATE retail_orders SET payment_status = 'refunded' WHERE id = :id",
            "UPDATE retail_orders SET status = 'archived' WHERE id = :id",
            "UPDATE retail_orders SET total_vnd = 0 WHERE id = :id",
            "UPDATE retail_orders SET shipping_fee_vnd = -1 WHERE id = :id",
        ):
            with pytest.raises(IntegrityError), engine.begin() as conn:
                conn.execute(text(sql), {"id": order_id})

        # Deleting batch sets batch_id to NULL on item
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM production_batches WHERE id = :bid"), {"bid": batch_id})
            linked = conn.execute(
                text("SELECT batch_id FROM retail_order_items WHERE id = :id"), {"id": item_id}
            ).scalar_one()
            assert linked is None

        # Deleting order cascades to items
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM retail_orders WHERE id = :id"), {"id": order_id})
            remaining = conn.execute(
                text("SELECT count(*) FROM retail_order_items WHERE id = :id"), {"id": item_id}
            ).scalar_one()
            assert remaining == 0
    finally:
        engine.dispose()


def _login(client, *, email: str, password: str) -> None:  # type: ignore[no-untyped-def]
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text


def _get_stock(db_url: str, product_id: uuid.UUID) -> int:
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            return int(
                db.scalar(select(Product.stock_quantity).where(Product.id == product_id)) or 0
            )
    finally:
        engine.dispose()


def test_buyer_checkout_splits_by_workshop_computes_shipping_and_deducts_stock(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="s2-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _, _ws1_id, p1_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="s2-artisan1@battrang.vn",
        workshop_slug="xuong-s2-one",
        workshop_name="Xưởng S2 Một",
        product_slug="sp-s2-one",
        product_name="Ấm trà Men Lam",
        price_vnd=400_000,
        stock_quantity=5,
        bank_bin="970436",
        bank_account_number="0123456789",
        bank_account_holder="NGUYEN VAN MOT",
    )
    _, _ws2_id, p2_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="s2-artisan2@battrang.vn",
        workshop_slug="xuong-s2-two",
        workshop_name="Xưởng S2 Hai",
        product_slug="sp-s2-two",
        product_name="Bình hoa Men Rạn",
        price_vnd=600_000,
        stock_quantity=5,
        bank_bin="970418",
        bank_account_number="9876543210",
        bank_account_holder="TRAN THI HAI",
    )
    _, _ws3_id, p3_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="s2-artisan3@battrang.vn",
        workshop_slug="xuong-s2-nobank",
        workshop_name="Xưởng S2 Không STK",
        product_slug="sp-s2-nobank",
        product_name="Đĩa Men Ngọc",
        price_vnd=200_000,
        stock_quantity=5,
    )

    payload_common = {
        "recipient_name": "Nguyễn Khách Hàng",
        "recipient_phone": "0987654321",
        "shipping_address": "Xã Bát Tràng, Thành phố Hà Nội",
        "buyer_note": "Đóng gói kỹ giúp tôi.",
    }

    with make_client() as anon:
        assert (
            anon.post(
                "/api/orders",
                json={
                    **payload_common,
                    "payment_method": "cod",
                    "items": [{"product_id": str(p1_id), "quantity": 1}],
                },
            ).status_code
            == 401
        )

    with make_client() as artisan:
        _login(artisan, email="s2-artisan1@battrang.vn", password="ArtisanPassword1")
        assert (
            artisan.post(
                "/api/orders",
                json={
                    **payload_common,
                    "payment_method": "cod",
                    "items": [{"product_id": str(p1_id), "quantity": 1}],
                },
            ).status_code
            == 403
        )

    with make_client() as buyer:
        _login(buyer, email="s2-buyer@battrang.vn", password="BuyerPassword1")
        no_bank = buyer.post(
            "/api/orders",
            json={
                **payload_common,
                "payment_method": "bank_transfer",
                "items": [{"product_id": str(p3_id), "quantity": 1}],
            },
        )
        assert no_bank.status_code == 400, no_bank.text
        assert no_bank.json()["error"]["code"] == "VIETQR_NOT_CONFIGURED"
        assert _get_stock(clean_auth_db, p3_id) == 5

        created = buyer.post(
            "/api/orders",
            json={
                **payload_common,
                "payment_method": "bank_transfer",
                "items": [
                    {"product_id": str(p1_id), "quantity": 2},
                    {"product_id": str(p2_id), "quantity": 2},
                ],
            },
        )
        assert created.status_code == 201, created.text
        orders = created.json()["data"]
        assert len(orders) == 2

        by_subtotal = {order["subtotal_vnd"]: order for order in orders}
        assert by_subtotal[800_000]["shipping_fee_vnd"] == 30_000
        assert by_subtotal[800_000]["total_vnd"] == 830_000
        assert by_subtotal[1_200_000]["shipping_fee_vnd"] == 0
        assert by_subtotal[1_200_000]["total_vnd"] == 1_200_000
        for order in orders:
            assert order["order_code"].startswith("DH-")
            assert order["detail_url"] == f"/don-hang/{order['order_code']}"
            assert order["payment_method"] == "bank_transfer"
            assert order["payment_status"] == "unpaid"
            assert order["status"] == "pending"

        assert _get_stock(clean_auth_db, p1_id) == 3
        assert _get_stock(clean_auth_db, p2_id) == 3

    engine = create_engine(clean_auth_db)
    try:
        with engine.connect() as conn:
            audit_count = conn.execute(
                text("SELECT count(*) FROM audit_logs WHERE action = 'order.created'")
            ).scalar_one()
            assert audit_count == 2
    finally:
        engine.dispose()


def test_buyer_checkout_idempotency_key_replays_without_duplicate_or_double_deduction(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="idem-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _, _, p1_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="idem-a1@battrang.vn",
        workshop_slug="xuong-idem-1",
        workshop_name="Xưởng Idem 1",
        product_slug="sp-idem-1",
        product_name="Cốc Men Lam",
        price_vnd=300_000,
        stock_quantity=5,
    )
    _, _, p2_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="idem-a2@battrang.vn",
        workshop_slug="xuong-idem-2",
        workshop_name="Xưởng Idem 2",
        product_slug="sp-idem-2",
        product_name="Đĩa Men Rạn",
        price_vnd=500_000,
        stock_quantity=5,
    )
    payload = {
        "recipient_name": "Lê Khách Idem",
        "recipient_phone": "0911223344",
        "shipping_address": "Xã Bát Tràng, Thành phố Hà Nội",
        "payment_method": "cod",
        "items": [
            {"product_id": str(p1_id), "quantity": 2},
            {"product_id": str(p2_id), "quantity": 1},
        ],
    }
    headers = {"Idempotency-Key": "idem-split-001"}

    with make_client() as buyer:
        _login(buyer, email="idem-buyer@battrang.vn", password="BuyerPassword1")
        first = buyer.post("/api/orders", json=payload, headers=headers)
        assert first.status_code == 201, first.text
        first_codes = sorted(o["order_code"] for o in first.json()["data"])
        assert len(first_codes) == 2

        second = buyer.post("/api/orders", json=payload, headers=headers)
        assert second.status_code == 200, second.text
        second_codes = sorted(o["order_code"] for o in second.json()["data"])
        assert second_codes == first_codes

    assert _get_stock(clean_auth_db, p1_id) == 3
    assert _get_stock(clean_auth_db, p2_id) == 4


def test_buyer_checkout_concurrent_last_item_for_update_prevents_oversell(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="race-buyer-1@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="race-buyer-2@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _, _, last_item_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="race-artisan@battrang.vn",
        workshop_slug="xuong-race",
        workshop_name="Xưởng Race",
        product_slug="sp-last-one",
        product_name="Độc bản cuối cùng",
        price_vnd=900_000,
        stock_quantity=1,
    )
    barrier = threading.Barrier(2)

    def _attempt_buy(email: str) -> int:
        with make_client() as buyer:
            _login(buyer, email=email, password="BuyerPassword1")
            buyer.get("/")
            barrier.wait(timeout=10)
            response = buyer.post(
                "/api/orders",
                json={
                    "recipient_name": "Người mua đồng thời",
                    "recipient_phone": "0933445566",
                    "shipping_address": "Xã Bát Tràng, Thành phố Hà Nội",
                    "payment_method": "cod",
                    "items": [{"product_id": str(last_item_id), "quantity": 1}],
                },
            )
            return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_attempt_buy, "race-buyer-1@battrang.vn"),
            executor.submit(_attempt_buy, "race-buyer-2@battrang.vn"),
        ]
        statuses = sorted(future.result(timeout=20) for future in futures)

    assert statuses == [201, 409]
    assert _get_stock(clean_auth_db, last_item_id) == 0


def _create_order(
    client: TestClient,
    *,
    product_id: uuid.UUID,
    quantity: int = 1,
    payment_method: str = "cod",
) -> dict[str, object]:
    response = client.post(
        "/api/orders",
        json={
            "recipient_name": "Nguyễn Khách",
            "recipient_phone": "0912345678",
            "shipping_address": "Xã Bát Tràng, Thành phố Hà Nội",
            "payment_method": payment_method,
            "items": [{"product_id": str(product_id), "quantity": quantity}],
        },
    )
    assert response.status_code == 201, response.text
    order: dict[str, object] = response.json()["data"][0]
    return order


def test_buyer_cancel_pending_unpaid_restores_stock_and_blocks_confirmed_or_foreign(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="s3-buyer-1@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="s3-buyer-2@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _, _, p1_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="s3-artisan-c@battrang.vn",
        workshop_slug="xuong-s3-cancel",
        workshop_name="Xưởng S3 Cancel",
        product_slug="sp-s3-cancel",
        product_name="Ấm trà Cancel",
        stock_quantity=6,
    )

    with make_client() as buyer1:
        _login(buyer1, email="s3-buyer-1@battrang.vn", password="BuyerPassword1")
        order = _create_order(buyer1, product_id=p1_id, quantity=2, payment_method="cod")
        order_code = str(order["order_code"])
        assert _get_stock(clean_auth_db, p1_id) == 4

    with make_client() as buyer2:
        _login(buyer2, email="s3-buyer-2@battrang.vn", password="BuyerPassword1")
        assert buyer2.post(f"/api/orders/{order_code}/cancel").status_code == 403

    with make_client() as buyer1:
        _login(buyer1, email="s3-buyer-1@battrang.vn", password="BuyerPassword1")
        cancelled = buyer1.post(f"/api/orders/{order_code}/cancel")
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["data"]["status"] == "cancelled"
        assert _get_stock(clean_auth_db, p1_id) == 6

        order2 = _create_order(buyer1, product_id=p1_id, quantity=1, payment_method="cod")
        code2 = str(order2["order_code"])

    with make_client() as artisan:
        _login(artisan, email="s3-artisan-c@battrang.vn", password="ArtisanPassword1")
        assert (
            artisan.patch(
                f"/api/artisan/orders/{code2}/status", json={"status": "confirmed"}
            ).status_code
            == 200
        )

    with make_client() as buyer1:
        _login(buyer1, email="s3-buyer-1@battrang.vn", password="BuyerPassword1")
        assert buyer1.post(f"/api/orders/{code2}/cancel").status_code == 409


def test_artisan_confirm_payment_enforces_unique_reference_and_advances_vietqr_order(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="s3-pay-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _, _, p1_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="s3-pay-a1@battrang.vn",
        workshop_slug="xuong-s3-pay1",
        workshop_name="Xưởng S3 Pay 1",
        product_slug="sp-s3-pay1",
        product_name="Bình VietQR 1",
        bank_bin="970436",
        bank_account_number="0123456789",
        bank_account_holder="NGUYEN PAY MOT",
    )
    _seed_workshop_product(
        clean_auth_db,
        email="s3-pay-other@battrang.vn",
        workshop_slug="xuong-s3-pay-other",
        workshop_name="Xưởng S3 Khác",
        product_slug="sp-s3-pay-other",
        product_name="Bình khác",
    )

    with make_client() as buyer:
        _login(buyer, email="s3-pay-buyer@battrang.vn", password="BuyerPassword1")
        o1 = _create_order(buyer, product_id=p1_id, payment_method="bank_transfer")
        o2 = _create_order(buyer, product_id=p1_id, payment_method="bank_transfer")
        code1, code2 = str(o1["order_code"]), str(o2["order_code"])

    with make_client() as other_artisan:
        _login(other_artisan, email="s3-pay-other@battrang.vn", password="ArtisanPassword1")
        assert (
            other_artisan.post(
                f"/api/artisan/orders/{code1}/confirm-payment",
                json={"payment_reference": "FT2600112233"},
            ).status_code
            == 403
        )

    with make_client() as artisan:
        _login(artisan, email="s3-pay-a1@battrang.vn", password="ArtisanPassword1")
        confirmed = artisan.post(
            f"/api/artisan/orders/{code1}/confirm-payment",
            json={"payment_reference": "FT2600112233"},
        )
        assert confirmed.status_code == 200, confirmed.text
        data = confirmed.json()["data"]
        assert data["payment_status"] == "paid"
        assert data["paid_at"] is not None
        assert data["status"] == "confirmed"

        duplicate = artisan.post(
            f"/api/artisan/orders/{code2}/confirm-payment",
            json={"payment_reference": "FT2600112233"},
        )
        assert duplicate.status_code == 409, duplicate.text
        assert duplicate.json()["error"]["code"] == "PAYMENT_REFERENCE_DUPLICATE"


def test_artisan_status_transitions_and_unpaid_cancel_stock_restore(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="s3-st-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _, _, p1_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="s3-st-artisan@battrang.vn",
        workshop_slug="xuong-s3-status",
        workshop_name="Xưởng S3 Status",
        product_slug="sp-s3-status",
        product_name="Bình Status",
        stock_quantity=10,
        bank_bin="970436",
        bank_account_number="0123456789",
        bank_account_holder="NGUYEN STATUS",
    )

    with make_client() as buyer:
        _login(buyer, email="s3-st-buyer@battrang.vn", password="BuyerPassword1")
        cod = _create_order(buyer, product_id=p1_id, quantity=1, payment_method="cod")
        cod2 = _create_order(buyer, product_id=p1_id, quantity=2, payment_method="cod")
        qr = _create_order(buyer, product_id=p1_id, quantity=1, payment_method="bank_transfer")
        c1, c2, c_qr = str(cod["order_code"]), str(cod2["order_code"]), str(qr["order_code"])

    with make_client() as artisan:
        _login(artisan, email="s3-st-artisan@battrang.vn", password="ArtisanPassword1")
        assert (
            artisan.patch(
                f"/api/artisan/orders/{c1}/status", json={"status": "shipping"}
            ).status_code
            == 409
        )
        assert (
            artisan.patch(
                f"/api/artisan/orders/{c_qr}/status", json={"status": "confirmed"}
            ).status_code
            == 409
        )
        for next_state in ("confirmed", "processing", "shipping", "delivered"):
            resp = artisan.patch(f"/api/artisan/orders/{c1}/status", json={"status": next_state})
            assert resp.status_code == 200, resp.text
            assert resp.json()["data"]["status"] == next_state

        assert (
            artisan.patch(
                f"/api/artisan/orders/{c1}/status", json={"status": "cancelled"}
            ).status_code
            == 409
        )

        assert (
            artisan.patch(
                f"/api/artisan/orders/{c2}/status", json={"status": "confirmed"}
            ).status_code
            == 200
        )
        cancel_cod2 = artisan.patch(
            f"/api/artisan/orders/{c2}/status",
            json={"status": "cancelled", "cancel_reason": "Khách hẹn lại sau"},
        )
        assert cancel_cod2.status_code == 200, cancel_cod2.text
        assert cancel_cod2.json()["data"]["status"] == "cancelled"
        assert _get_stock(clean_auth_db, p1_id) == 8


def test_artisan_batch_linking_enforces_workshop_ownership(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="s3-b-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _, _, p1_id, own_batch_id = _seed_workshop_product(
        clean_auth_db,
        email="s3-b-a1@battrang.vn",
        workshop_slug="xuong-s3-b1",
        workshop_name="Xưởng S3 Batch 1",
        product_slug="sp-s3-b1",
        product_name="Ấm Batch 1",
        batch_code="BT-OWN-99",
    )
    _, _, _p2_id, foreign_batch_id = _seed_workshop_product(
        clean_auth_db,
        email="s3-b-a2@battrang.vn",
        workshop_slug="xuong-s3-b2",
        workshop_name="Xưởng S3 Batch 2",
        product_slug="sp-s3-b2",
        product_name="Ấm Batch 2",
        batch_code="BT-FOREIGN-99",
    )
    assert own_batch_id is not None and foreign_batch_id is not None

    with make_client() as buyer:
        _login(buyer, email="s3-b-buyer@battrang.vn", password="BuyerPassword1")
        order = _create_order(buyer, product_id=p1_id, payment_method="cod")
        order_code = str(order["order_code"])
        items = order["items"]
        assert isinstance(items, list)
        item_id = str(items[0]["id"])

    with make_client() as artisan:
        _login(artisan, email="s3-b-a1@battrang.vn", password="ArtisanPassword1")
        foreign_resp = artisan.patch(
            f"/api/artisan/orders/{order_code}/items/{item_id}/batch",
            json={"batch_id": str(foreign_batch_id)},
        )
        assert foreign_resp.status_code == 403, foreign_resp.text

        linked = artisan.patch(
            f"/api/artisan/orders/{order_code}/items/{item_id}/batch",
            json={"batch_id": str(own_batch_id)},
        )
        assert linked.status_code == 200, linked.text
        assert linked.json()["data"]["items"][0]["batch_code"] == "BT-OWN-99"

        unlinked = artisan.patch(
            f"/api/artisan/orders/{order_code}/items/{item_id}/batch",
            json={"batch_id": None},
        )
        assert unlinked.status_code == 200, unlinked.text
        assert unlinked.json()["data"]["items"][0]["batch_id"] is None


def test_admin_lists_all_orders_and_cancels_incident_with_required_reason_and_stock_restore(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="s3-adm-admin@battrang.vn",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="s3-adm-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _, _, p1_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="s3-adm-artisan@battrang.vn",
        workshop_slug="xuong-s3-admin",
        workshop_name="Xưởng S3 Admin",
        product_slug="sp-s3-admin",
        product_name="Lọ Admin",
        stock_quantity=5,
    )

    with make_client() as buyer:
        _login(buyer, email="s3-adm-buyer@battrang.vn", password="BuyerPassword1")
        o1 = _create_order(buyer, product_id=p1_id, quantity=2, payment_method="cod")
        o2 = _create_order(buyer, product_id=p1_id, quantity=1, payment_method="cod")
        code1, code2 = str(o1["order_code"]), str(o2["order_code"])

    with make_client() as artisan:
        _login(artisan, email="s3-adm-artisan@battrang.vn", password="ArtisanPassword1")
        for next_state in ("confirmed", "processing", "shipping", "delivered"):
            assert (
                artisan.patch(
                    f"/api/artisan/orders/{code2}/status", json={"status": next_state}
                ).status_code
                == 200
            )

    with make_client() as admin:
        _login(admin, email="s3-adm-admin@battrang.vn", password="AdminPassword1")
        listing = admin.get("/api/admin/orders?status=pending")
        assert listing.status_code == 200
        assert [row["order_code"] for row in listing.json()["data"]] == [code1]

        missing_reason = admin.post(
            f"/api/admin/orders/{code1}/cancel", json={"cancel_reason": "  "}
        )
        assert missing_reason.status_code == 422

        cancelled = admin.post(
            f"/api/admin/orders/{code1}/cancel",
            json={"cancel_reason": "Vỡ hàng khi kiểm định đóng gói"},
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["data"]["status"] == "cancelled"
        assert _get_stock(clean_auth_db, p1_id) == 4

        delivered_cancel = admin.post(
            f"/api/admin/orders/{code2}/cancel",
            json={"cancel_reason": "Sự cố sau giao"},
        )
        assert delivered_cancel.status_code == 409


def test_order_vietqr_png_rbac_and_hides_after_paid_or_cancelled(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="s4-qr-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="s4-qr-buyer2@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="s4-qr-admin@battrang.vn",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    _, _, p1_id, _ = _seed_workshop_product(
        clean_auth_db,
        email="s4-qr-a1@battrang.vn",
        workshop_slug="xuong-s4-qr1",
        workshop_name="Xưởng S4 QR 1",
        product_slug="sp-s4-qr1",
        product_name="Bình VietQR",
        bank_bin="970436",
        bank_account_number="0123456789",
        bank_account_holder="NGUYEN VIET QR",
    )
    _seed_workshop_product(
        clean_auth_db,
        email="s4-qr-a2@battrang.vn",
        workshop_slug="xuong-s4-qr2",
        workshop_name="Xưởng S4 QR 2",
        product_slug="sp-s4-qr2",
        product_name="Bình khác",
    )

    with make_client() as buyer:
        _login(buyer, email="s4-qr-buyer@battrang.vn", password="BuyerPassword1")
        qr_order = _create_order(buyer, product_id=p1_id, payment_method="bank_transfer")
        cod_order = _create_order(buyer, product_id=p1_id, payment_method="cod")
        cancel_order = _create_order(buyer, product_id=p1_id, payment_method="bank_transfer")
        qr_code = str(qr_order["order_code"])
        cod_code = str(cod_order["order_code"])
        cancel_code = str(cancel_order["order_code"])
        assert buyer.post(f"/api/orders/{cancel_code}/cancel").status_code == 200

        buyer_png = buyer.get(f"/api/orders/{qr_code}/vietqr")
        assert buyer_png.status_code == 200, buyer_png.text
        assert buyer_png.headers["content-type"] == "image/png"
        image = Image.open(io.BytesIO(buyer_png.content))
        assert image.format == "PNG"
        assert image.width > 100

        assert buyer.get(f"/api/orders/{cod_code}/vietqr").status_code == 404
        assert buyer.get(f"/api/orders/{cancel_code}/vietqr").status_code == 404

    with make_client() as anon:
        assert anon.get(f"/api/orders/{qr_code}/vietqr").status_code == 401

    with make_client() as buyer2:
        _login(buyer2, email="s4-qr-buyer2@battrang.vn", password="BuyerPassword1")
        assert buyer2.get(f"/api/orders/{qr_code}/vietqr").status_code == 403

    with make_client() as other_artisan:
        _login(other_artisan, email="s4-qr-a2@battrang.vn", password="ArtisanPassword1")
        assert other_artisan.get(f"/api/orders/{qr_code}/vietqr").status_code == 403

    with make_client() as admin:
        _login(admin, email="s4-qr-admin@battrang.vn", password="AdminPassword1")
        assert admin.get(f"/api/orders/{qr_code}/vietqr").status_code == 200

    with make_client() as artisan:
        _login(artisan, email="s4-qr-a1@battrang.vn", password="ArtisanPassword1")
        assert artisan.get(f"/api/orders/{qr_code}/vietqr").status_code == 200
        assert (
            artisan.post(
                f"/api/artisan/orders/{qr_code}/confirm-payment",
                json={"payment_reference": "FT-PAID-99"},
            ).status_code
            == 200
        )
        assert artisan.get(f"/api/orders/{qr_code}/vietqr").status_code == 404


def test_retail_order_ssr_pages_rbac_navigation_qr_plate_and_batch_link(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="s4-ssr-buyer@battrang.vn",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="s4-ssr-admin@battrang.vn",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    _, _, p1_id, batch_id = _seed_workshop_product(
        clean_auth_db,
        email="s4-ssr-artisan@battrang.vn",
        workshop_slug="xuong-s4-ssr",
        workshop_name="Xưởng S4 SSR",
        product_slug="sp-s4-ssr",
        product_name="Lọ Men Lam SSR",
        bank_bin="970436",
        bank_account_number="0123456789",
        bank_account_holder="NGUYEN SSR",
        batch_code="BT-SSR-99",
    )
    assert batch_id is not None

    with make_client() as buyer:
        _login(buyer, email="s4-ssr-buyer@battrang.vn", password="BuyerPassword1")
        order = _create_order(buyer, product_id=p1_id, payment_method="bank_transfer")
        code = str(order["order_code"])
        items = order["items"]
        assert isinstance(items, list)
        item_id = str(items[0]["id"])

        home = buyer.get("/")
        assert home.status_code == 200
        assert 'href="/don-hang"' in home.text

        checkout = buyer.get("/dat-hang")
        assert checkout.status_code == 200
        assert "order_checkout.js" in checkout.text

        listing = buyer.get("/don-hang")
        assert listing.status_code == 200
        assert code in listing.text

        detail = buyer.get(f"/don-hang/{code}")
        assert detail.status_code == 200
        assert "order-steps" in detail.text
        assert "qr-plate" in detail.text
        assert f"/api/orders/{code}/vietqr" in detail.text
        assert "btn-danger-outline" in detail.text
        assert "data-copy-value" in detail.text

        assert buyer.get("/nghe-nhan/don-hang").status_code == 403
        assert buyer.get("/quan-tri/don-hang").status_code == 403

    with make_client() as artisan:
        _login(artisan, email="s4-ssr-artisan@battrang.vn", password="ArtisanPassword1")
        artisan_page = artisan.get("/nghe-nhan/don-hang")
        assert artisan_page.status_code == 200
        assert 'href="/nghe-nhan/don-hang"' in artisan_page.text
        assert "BT-SSR-99" in artisan_page.text
        assert "artisan_orders.js" in artisan_page.text
        assert artisan.get("/quan-tri/don-hang").status_code == 403

        assert (
            artisan.patch(
                f"/api/artisan/orders/{code}/items/{item_id}/batch",
                json={"batch_id": str(batch_id)},
            ).status_code
            == 200
        )

    with make_client() as buyer:
        _login(buyer, email="s4-ssr-buyer@battrang.vn", password="BuyerPassword1")
        detail_with_batch = buyer.get(f"/don-hang/{code}")
        assert detail_with_batch.status_code == 200
        assert 'href="/lo-gom/BT-SSR-99"' in detail_with_batch.text

    with make_client() as admin:
        _login(admin, email="s4-ssr-admin@battrang.vn", password="AdminPassword1")
        admin_page = admin.get("/quan-tri/don-hang")
        assert admin_page.status_code == 200
        assert 'href="/quan-tri/don-hang"' in admin_page.text
        assert code in admin_page.text
        assert "admin_orders.js" in admin_page.text
