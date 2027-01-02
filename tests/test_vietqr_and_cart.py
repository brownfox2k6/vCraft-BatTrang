"""Unit and integration tests for VietQR, workshop bank info, product stock, and cart (#98)."""

from __future__ import annotations

import io
import uuid

import pytest
from PIL import Image
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.auth import User, UserRole
from app.models.product import Category, GlazeType, Product
from app.models.workshop import Workshop
from tests.conftest import ClientFactory


def _seed_owner_and_workshop(
    db: Session,
    *,
    email: str,
    slug: str,
    name_vi: str,
) -> tuple[User, Workshop]:
    pw = Argon2PasswordHasher().hash("ArtisanPassword1")
    owner = User(
        email=email,
        full_name=f"Nghệ nhân {name_vi}",
        password_hash=pw,
        role=UserRole.ARTISAN.value,
        is_active=True,
    )
    db.add(owner)
    db.flush()
    ws = Workshop(
        owner_user_id=owner.id,
        slug=slug,
        name_vi=name_vi,
        artisan_name=owner.full_name,
        phone="0912345678",
        address_vi="Xóm 1, Xã Bát Tràng, Thành phố Hà Nội",
        history_vi="Xưởng gốm gia truyền tại Xã Bát Tràng, Thành phố Hà Nội.",
        opening_hours="08:00 - 17:30",
        is_verified=True,
        is_active=True,
    )
    db.add(ws)
    db.flush()
    return owner, ws


def test_db_check_constraints_for_workshop_bank_and_product_stock(
    clean_auth_db: str,
) -> None:
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            _owner, ws = _seed_owner_and_workshop(
                db,
                email="constraint-ws@battrang.vn",
                slug="xuong-constraint-98",
                name_vi="Xưởng Kiểm Tra",
            )
            cat = db.scalar(select(Category).limit(1))
            assert cat is not None
            product = Product(
                workshop_id=ws.id,
                category_id=cat.id,
                slug="sp-constraint-98",
                name_vi="Bình men lam kiểm tra",
                description_vi="Tác phẩm gốm vẽ tay kiểm tra ràng buộc.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=500_000,
                is_published=True,
            )
            db.add(product)
            db.commit()
            ws_id = ws.id
            product_id = product.id

        # Partial bank info must fail ck_workshops_bank_complete
        for bank_bin, bank_acc, bank_holder in (
            ("970436", None, None),
            ("970436", "0123456789", None),
            ("970436", "0123456789", "   "),
            ("", "0123456789", "NGUYEN VAN AN"),
        ):
            with pytest.raises(IntegrityError), engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE workshops SET bank_bin = :b, bank_account_number = :n, "
                        "bank_account_holder = :h WHERE id = :id"
                    ),
                    {
                        "b": bank_bin,
                        "n": bank_acc,
                        "h": bank_holder,
                        "id": uuid.UUID(str(ws_id)),
                    },
                )

        # Complete bank info succeeds
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE workshops SET bank_bin = '970436', "
                    "bank_account_number = '0123456789', "
                    "bank_account_holder = 'NGUYEN VAN AN' WHERE id = :id"
                ),
                {"id": ws_id},
            )

        # Negative stock_quantity must fail ck_products_stock_nonnegative
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text("UPDATE products SET stock_quantity = -1 WHERE id = :id"),
                {"id": product_id},
            )
    finally:
        engine.dispose()


def _parse_emv_tlv(data: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    pos = 0
    while pos < len(data):
        tag = data[pos : pos + 2]
        length = int(data[pos + 2 : pos + 4])
        value = data[pos + 4 : pos + 4 + length]
        fields[tag] = value
        pos += 4 + length
    assert pos == len(data)
    return fields


def test_vietqr_service_emvco_payload_crc_and_png() -> None:
    from app.services.vietqr_service import (
        SUPPORTED_BANKS,
        build_vietqr_payload,
        build_vietqr_png,
        crc16_ccitt_false,
        normalize_bank_account_holder,
    )

    # Standard EMVCo CRC-16/CCITT-FALSE check vector
    assert crc16_ccitt_false("123456789") == "29B1"

    expected_bins = {
        "970436",
        "970418",
        "970415",
        "970407",
        "970422",
        "970416",
        "970432",
        "970423",
        "970405",
        "970403",
        "970441",
        "970437",
    }
    assert {bank.bin_code for bank in SUPPORTED_BANKS} == expected_bins

    assert normalize_bank_account_holder("Nguyễn Văn An — Xưởng Gốm") == "NGUYEN VAN AN XUONG GOM"

    payload = build_vietqr_payload("970436", "0123456789", 450_000, "VCRAFT DH001")
    assert payload.startswith("000201010212")
    tlv = _parse_emv_tlv(payload)
    assert tlv["00"] == "01"
    assert tlv["01"] == "12"
    assert tlv["53"] == "704"
    assert tlv["54"] == "450000"
    assert tlv["58"] == "VN"
    assert tlv["63"] == crc16_ccitt_false(payload[:-4])

    tag_38 = _parse_emv_tlv(tlv["38"])
    assert tag_38["00"] == "A000000727"
    assert tag_38["02"] == "QRIBFTTA"
    beneficiary = _parse_emv_tlv(tag_38["01"])
    assert beneficiary["00"] == "970436"
    assert beneficiary["01"] == "0123456789"

    tag_62 = _parse_emv_tlv(tlv["62"])
    assert tag_62["08"] == "VCRAFT DH001"

    png_bytes = build_vietqr_png("970436", "0123456789", 450_000, "VCRAFT DH001")
    with Image.open(io.BytesIO(png_bytes)) as img:
        assert img.format == "PNG"
        assert img.width >= 200
        assert img.height >= 200

    with pytest.raises(ValueError):
        build_vietqr_payload("999999", "0123456789", 10_000, "TEST")
    with pytest.raises(ValueError):
        build_vietqr_payload("970436", "123", 10_000, "TEST")
    with pytest.raises(ValueError):
        build_vietqr_payload("970436", "0123456789", 0, "TEST")


def _login(client, *, email: str, password: str) -> None:  # type: ignore[no-untyped-def]
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text


def _seed_buyer(db: Session, *, email: str = "buyer98@battrang.vn") -> User:
    buyer = User(
        email=email,
        full_name="Khách Mua Gốm",
        password_hash=Argon2PasswordHasher().hash("BuyerPassword1"),
        role=UserRole.BUYER.value,
        is_active=True,
    )
    db.add(buyer)
    db.flush()
    return buyer


def test_workshop_bank_config_validation_and_public_privacy_invariant(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            _owner, ws = _seed_owner_and_workshop(
                db,
                email="bank-artisan@battrang.vn",
                slug="xuong-vietqr-98",
                name_vi="Xưởng VietQR An Gốm",
            )
            cat = db.scalar(select(Category).limit(1))
            assert cat is not None
            product = Product(
                workshop_id=ws.id,
                category_id=cat.id,
                slug="binh-vietqr-98",
                name_vi="Bình hoa men lam VietQR",
                description_vi="Bình hoa vẽ tay thủ công tại Xã Bát Tràng.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=450_000,
                is_published=True,
                sale_enabled=True,
                stock_quantity=10,
            )
            db.add(product)
            db.commit()
            product_id = str(product.id)
    finally:
        engine.dispose()

    secret_account = "0123456789"
    with make_client() as artisan:
        _login(artisan, email="bank-artisan@battrang.vn", password="ArtisanPassword1")

        # Partial bank info rejected (422)
        partial = artisan.patch(
            "/api/artisan/workshop",
            json={"bank_bin": "970436", "bank_account_number": secret_account},
        )
        assert partial.status_code == 422
        assert "bank_account_holder" in partial.json()["meta"]["field_errors"]

        # Invalid BIN & non-digit account number rejected (422)
        bad = artisan.patch(
            "/api/artisan/workshop",
            json={
                "bank_bin": "999999",
                "bank_account_number": "ABC123",
                "bank_account_holder": "A",
            },
        )
        assert bad.status_code == 422
        errs = bad.json()["meta"]["field_errors"]
        assert {"bank_bin", "bank_account_number", "bank_account_holder"}.issubset(errs)

        # Valid complete bank config succeeds & normalizes holder name
        ok = artisan.patch(
            "/api/artisan/workshop",
            json={
                "bank_bin": "970436",
                "bank_account_number": secret_account,
                "bank_account_holder": "Nguyễn Văn An",
            },
        )
        assert ok.status_code == 200, ok.text
        data = ok.json()["data"]
        assert data["bank_bin"] == "970436"
        assert data["bank_account_number"] == secret_account
        assert data["bank_account_holder"] == "NGUYEN VAN AN"
        assert data["supports_vietqr"] is True

    # STRICT SECURITY INVARIANT: public endpoints/pages never expose bank secrets
    with make_client() as anon:
        for url in (
            "/api/workshops",
            "/xuong/xuong-vietqr-98",
            "/api/workshops/map",
            "/ban-do",
            "/san-pham/binh-vietqr-98",
        ):
            resp = anon.get(url)
            assert resp.status_code == 200, url
            for forbidden in (
                secret_account,
                "bank_account_number",
                "bank_bin",
                "bank_account_holder",
            ):
                assert forbidden not in resp.text, f"Leaked {forbidden} in {url}"

        preview = anon.post(
            "/api/cart/preview",
            json={"items": [{"product_id": product_id, "quantity": 1}]},
        )
        assert preview.status_code == 200, preview.text
        for forbidden in (
            secret_account,
            "bank_account_number",
            "bank_bin",
            "bank_account_holder",
        ):
            assert forbidden not in preview.text
        assert preview.json()["data"]["groups"][0]["supports_vietqr"] is True

    # Artisan can clear all three bank fields back to NULL cleanly
    with make_client() as artisan:
        _login(artisan, email="bank-artisan@battrang.vn", password="ArtisanPassword1")
        cleared = artisan.patch(
            "/api/artisan/workshop",
            json={
                "bank_bin": None,
                "bank_account_number": None,
                "bank_account_holder": None,
            },
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["data"]["supports_vietqr"] is False
        assert cleared.json()["data"]["bank_account_number"] is None


def test_product_stock_toggle_detail_page_and_cart_preview_rules(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            _o1, ws_a = _seed_owner_and_workshop(
                db,
                email="cart-ws-a@battrang.vn",
                slug="xuong-cart-a",
                name_vi="Xưởng Gốm A",
            )
            ws_a.bank_bin = "970436"
            ws_a.bank_account_number = "111222333444"
            ws_a.bank_account_holder = "NGUYEN VAN A"
            _o2, ws_b = _seed_owner_and_workshop(
                db,
                email="cart-ws-b@battrang.vn",
                slug="xuong-cart-b",
                name_vi="Xưởng Gốm B",
            )
            cat = db.scalar(select(Category).limit(1))
            assert cat is not None
            cat_id = str(cat.id)
            p_b = Product(
                workshop_id=ws_b.id,
                category_id=cat.id,
                slug="binh-freeship-b",
                name_vi="Bình men ngọc B",
                description_vi="Bình men ngọc cao cấp từ Xã Bát Tràng.",
                glaze_type=GlazeType.MEN_NGOC.value,
                price_vnd=600_000,
                is_published=True,
                sale_enabled=True,
                stock_quantity=5,
            )
            p_off = Product(
                workshop_id=ws_b.id,
                category_id=cat.id,
                slug="binh-chi-dat-si",
                name_vi="Choé thờ chỉ đặt sỉ",
                description_vi="Sản phẩm chỉ nhận báo giá sỉ.",
                glaze_type=GlazeType.MEN_RAN.value,
                price_vnd=1_500_000,
                is_published=True,
                sale_enabled=False,
                stock_quantity=8,
            )
            db.add_all([p_b, p_off])
            db.commit()
            p_b_id = str(p_b.id)
            p_off_id = str(p_off.id)
    finally:
        engine.dispose()

    with make_client() as artisan:
        _login(artisan, email="cart-ws-a@battrang.vn", password="ArtisanPassword1")
        bad_stock = artisan.post(
            "/api/artisan/products",
            json={
                "category_id": cat_id,
                "name_vi": "Cốc men lam lỗi kho",
                "description_vi": "Mô tả cốc gốm kiểm tra âm kho.",
                "glaze_type": "men_lam",
                "price_vnd": 200_000,
                "stock_quantity": -5,
            },
        )
        assert bad_stock.status_code == 422
        assert "stock_quantity" in bad_stock.json()["meta"]["field_errors"]

        created = artisan.post(
            "/api/artisan/products",
            json={
                "category_id": cat_id,
                "name_vi": "Cốc men lam A",
                "description_vi": "Cốc men lam vẽ tay thủ công Xã Bát Tràng.",
                "glaze_type": "men_lam",
                "price_vnd": 200_000,
                "stock_quantity": 3,
                "sale_enabled": True,
            },
        )
        assert created.status_code == 201, created.text
        p_a = created.json()["data"]
        assert p_a["stock_quantity"] == 3
        assert p_a["sale_enabled"] is True
        p_a_id = p_a["id"]
        p_a_slug = p_a["slug"]

    with make_client() as anon:
        # Product detail shows stock badge & add-to-cart for sellable product
        detail_ok = anon.get(f"/san-pham/{p_a_slug}")
        assert detail_ok.status_code == 200
        assert "data-cart-add" in detail_ok.text
        assert "3" in detail_ok.text

        # Product with sale_enabled=False hides add-to-cart
        detail_off = anon.get("/san-pham/binh-chi-dat-si")
        assert detail_off.status_code == 200
        assert "data-cart-add" not in detail_off.text

        # Multi-workshop cart preview: ws_a < 1M (ship 30k), ws_b >= 1M (freeship 0)
        missing_id = str(uuid.uuid4())
        preview = anon.post(
            "/api/cart/preview",
            json={
                "items": [
                    {"product_id": p_a_id, "quantity": 2},
                    {"product_id": p_b_id, "quantity": 2},
                    {"product_id": p_off_id, "quantity": 1},
                    {"product_id": missing_id, "quantity": 1},
                ]
            },
        )
        assert preview.status_code == 200, preview.text
        data = preview.json()["data"]
        assert data["grand_subtotal_vnd"] == 400_000 + 1_200_000
        assert data["grand_shipping_vnd"] == 30_000
        assert data["grand_total_vnd"] == 1_630_000

        by_slug = {g["workshop_slug"]: g for g in data["groups"]}
        assert by_slug["xuong-cart-a"]["subtotal_vnd"] == 400_000
        assert by_slug["xuong-cart-a"]["shipping_fee_vnd"] == 30_000
        assert by_slug["xuong-cart-a"]["total_vnd"] == 430_000
        assert by_slug["xuong-cart-a"]["supports_vietqr"] is True
        assert by_slug["xuong-cart-b"]["subtotal_vnd"] == 1_200_000
        assert by_slug["xuong-cart-b"]["shipping_fee_vnd"] == 0
        assert by_slug["xuong-cart-b"]["total_vnd"] == 1_200_000
        assert by_slug["xuong-cart-b"]["supports_vietqr"] is False

        warnings_by_id = {w["product_id"]: w["warning"] for w in data["warnings"]}
        assert warnings_by_id[p_off_id] == "sale_disabled"
        assert warnings_by_id[missing_id] == "unavailable"

        # Exceeding stock emits insufficient_stock warning and does NOT inflate subtotal/freeship
        over = anon.post(
            "/api/cart/preview",
            json={"items": [{"product_id": p_a_id, "quantity": 9}]},
        )
        assert over.status_code == 200
        over_data = over.json()["data"]
        assert over_data["warnings"][0]["warning"] == "insufficient_stock"
        assert over_data["grand_subtotal_vnd"] == 0
        assert over_data["grand_shipping_vnd"] == 0

        # Uppercase & lowercase variants of the same UUID merge into one line
        dup_case = anon.post(
            "/api/cart/preview",
            json={
                "items": [
                    {"product_id": p_a_id.lower(), "quantity": 1},
                    {"product_id": p_a_id.upper(), "quantity": 1},
                ]
            },
        )
        assert dup_case.status_code == 200
        dup_items = dup_case.json()["data"]["groups"][0]["items"]
        assert len(dup_items) == 1
        assert dup_items[0]["quantity"] == 2

        # Enforces max 50 lines
        too_many = anon.post(
            "/api/cart/preview",
            json={"items": [{"product_id": str(uuid.uuid4()), "quantity": 1} for _ in range(51)]},
        )
        assert too_many.status_code == 422


def test_cart_to_rfq_prefill_and_header_cart_visibility(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            _buyer = _seed_buyer(db)
            _o1, ws_a = _seed_owner_and_workshop(
                db,
                email="rfq-cart-a@battrang.vn",
                slug="xuong-rfq-cart-a",
                name_vi="Xưởng Men Lam RFQ",
            )
            cat = db.scalar(select(Category).limit(1))
            assert cat is not None
            p1 = Product(
                workshop_id=ws_a.id,
                category_id=cat.id,
                slug="am-tra-rfq-98",
                name_vi="Ấm trà sen men lam",
                name_en="Cobalt Lotus Teapot",
                description_vi="Ấm trà vẽ tay hoa sen.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=450_000,
                is_published=True,
                sale_enabled=True,
                stock_quantity=10,
            )
            p2 = Product(
                workshop_id=ws_a.id,
                category_id=cat.id,
                slug="binh-hoa-rfq-98",
                name_vi="Bình hoa men rạn",
                name_en="Crackle Glaze Vase",
                description_vi="Bình hoa men rạn cổ.",
                glaze_type=GlazeType.MEN_RAN.value,
                price_vnd=800_000,
                is_published=True,
                sale_enabled=True,
                stock_quantity=5,
            )
            db.add_all([p1, p2])
            db.commit()
            p1_id, p2_id = str(p1.id), str(p2.id)
    finally:
        engine.dispose()

    # Guest sees cart toggle in header
    with make_client() as anon:
        home_vi = anon.get("/")
        assert home_vi.status_code == 200
        assert "data-cart-toggle" in home_vi.text
        assert "data-cart-count" in home_vi.text

        anon.cookies.set(LANG_COOKIE_NAME, "en")
        home_en = anon.get("/")
        assert home_en.status_code == 200
        assert "data-cart-drawer" in home_en.text

    # Artisan does NOT see cart toggle in public header
    with make_client() as artisan:
        _login(artisan, email="rfq-cart-a@battrang.vn", password="ArtisanPassword1")
        artisan_home = artisan.get("/")
        assert artisan_home.status_code == 200
        assert "data-cart-toggle" not in artisan_home.text

    # Buyer sees pre-filled RFQ form for multi-item and single-item ?cart_items=
    with make_client() as buyer:
        _login(buyer, email="buyer98@battrang.vn", password="BuyerPassword1")
        multi = buyer.get(f"/yeu-cau-bao-gia/tao?cart_items={p1_id}:3,{p2_id}:2,bad:1")
        assert multi.status_code == 200
        assert "Yêu cầu báo giá sỉ: Ấm trà sen men lam (+ 1 mẫu)" in multi.text
        assert "1. Ấm trà sen men lam" in multi.text
        assert "2. Bình hoa men rạn" in multi.text
        assert 'value="5"' in multi.text

        single = buyer.get(f"/yeu-cau-bao-gia/tao?cart_items={p1_id}:4")
        assert single.status_code == 200
        assert f'value="{p1_id}"' in single.text
        assert 'value="4"' in single.text
