"""Integration tests for Artisan Workspace product CRUD, categories, and SSR (Issue #17)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.audit import AuditLog
from app.models.auth import User, UserRole
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category
from app.models.workshop import Workshop
from app.services.audit_service import AuditAction
from tests.conftest import ClientFactory


@contextmanager
def _db_session(db_url: str) -> Iterator[Session]:
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


def _create_media_asset(
    db: Session,
    *,
    owner_user_id: uuid.UUID,
    category: MediaCategory,
    stem: str,
) -> MediaAsset:
    asset = MediaAsset(
        id=uuid.uuid4(),
        owner_user_id=owner_user_id,
        category=category.value,
        original_filename=f"{stem}.png",
        mime_type="image/webp",
        width=960,
        height=720,
        size_bytes=32_000,
        thumb_path=f"{category.value}/{stem}_thumb.webp",
        medium_path=f"{category.value}/{stem}_medium.webp",
        large_path=f"{category.value}/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


@dataclass(frozen=True)
class SeededArtisan:
    user_id: uuid.UUID
    workshop_id: uuid.UUID
    email: str
    slug: str
    product_media_ids: list[str]
    workshop_media_id: str


def _seed_user(
    db_url: str,
    *,
    email: str,
    full_name: str,
    role: UserRole,
    is_active: bool = True,
) -> uuid.UUID:
    hasher = Argon2PasswordHasher()
    with _db_session(db_url) as db:
        user = User(
            email=email,
            full_name=full_name,
            password_hash=hasher.hash("ValidPassword1"),
            role=role.value,
            is_active=is_active,
        )
        db.add(user)
        db.commit()
        return user.id


def _seed_artisan(
    db_url: str,
    *,
    email: str,
    slug: str,
    name_vi: str,
    artisan_name: str = "Nghệ nhân Bát Tràng",
    is_verified: bool = True,
    is_active: bool = True,
) -> SeededArtisan:
    hasher = Argon2PasswordHasher()
    with _db_session(db_url) as db:
        user = User(
            email=email,
            full_name=artisan_name,
            password_hash=hasher.hash("ValidPassword1"),
            role=UserRole.ARTISAN.value,
            is_active=True,
        )
        db.add(user)
        db.flush()

        p1 = _create_media_asset(
            db, owner_user_id=user.id, category=MediaCategory.PRODUCT, stem=f"{slug}_p1"
        )
        p2 = _create_media_asset(
            db, owner_user_id=user.id, category=MediaCategory.PRODUCT, stem=f"{slug}_p2"
        )
        w1 = _create_media_asset(
            db,
            owner_user_id=user.id,
            category=MediaCategory.WORKSHOP,
            stem=f"{slug}_w1",
        )

        workshop = Workshop(
            owner_user_id=user.id,
            slug=slug,
            name_vi=name_vi,
            artisan_name=artisan_name,
            phone="0912345678",
            address_vi="Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
            history_vi="Bốn thế hệ làm gốm truyền thống tại Xã Bát Tràng.",
            opening_hours="08:00 - 17:30",
            is_open_now=True,
            has_experience=True,
            latitude=Decimal("20.977200"),
            longitude=Decimal("105.914500"),
            is_verified=is_verified,
            is_active=is_active,
        )
        db.add(workshop)
        db.commit()
        return SeededArtisan(
            user_id=user.id,
            workshop_id=workshop.id,
            email=email,
            slug=slug,
            product_media_ids=[str(p1.id), str(p2.id)],
            workshop_media_id=str(w1.id),
        )


def _login(client: TestClient, *, email: str) -> None:
    resp = client.post("/api/auth/login", json={"email": email, "password": "ValidPassword1"})
    assert resp.status_code == 200, resp.text


def _get_category_id(db_url: str, slug: str) -> str:
    with _db_session(db_url) as db:
        cat = db.scalar(select(Category).where(Category.slug == slug))
        assert cat is not None
        return str(cat.id)


def test_public_categories_api_returns_seeded_bilingual_categories(
    make_client: ClientFactory,
) -> None:
    with make_client() as client:
        vi_resp = client.get("/api/categories")
        assert vi_resp.status_code == 200
        body = vi_resp.json()
        assert body["error"] is None
        items = body["data"]
        slugs = [item["slug"] for item in items]
        assert slugs == ["am-chen", "binh-hoa", "do-tho", "coc-qua-tang", "bat-dia"]
        assert items[0]["name_vi"] == "Ấm chén"
        assert items[0]["name_en"] == "Tea Sets"
        assert items[0]["name"] == "Ấm chén"

        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get("/api/categories")
        assert en_resp.status_code == 200
        assert en_resp.json()["data"][0]["name"] == "Tea Sets"


def test_artisan_product_crud_unique_slug_media_and_validation(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    artisan = _seed_artisan(
        clean_auth_db,
        email="artisan.crud@battrang.vn",
        slug="xuong-an-gom",
        name_vi="Xưởng An Gốm",
    )
    tea_cat_id = _get_category_id(clean_auth_db, "am-chen")
    vase_cat_id = _get_category_id(clean_auth_db, "binh-hoa")

    with make_client() as client:
        _login(client, email=artisan.email)

        # Create first product (explicit cover_media_id = second image)
        create_1 = client.post(
            "/api/artisan/products",
            json={
                "category_id": tea_cat_id,
                "name_vi": "Ấm trà men lam vẽ sen",
                "name_en": "Cobalt Lotus Tea Set",
                "description_vi": "Ấm trà vẽ tay hoa sen bằng men lam cổ truyền nung 1280 độ C.",
                "description_en": "Hand-painted cobalt lotus tea set fired at 1280C.",
                "glaze_type": "men_lam",
                "price_vnd": 650000,
                "dimensions": "Cao 11cm × ĐK 9cm",
                "media_ids": artisan.product_media_ids,
                "cover_media_id": artisan.product_media_ids[1],
                "is_published": True,
            },
        )
        assert create_1.status_code == 201, create_1.text
        p1 = create_1.json()["data"]
        assert p1["slug"] == "am-tra-men-lam-ve-sen"
        assert p1["workshop_id"] == str(artisan.workshop_id)
        assert p1["cover_media_id"] == artisan.product_media_ids[1]
        assert [m["id"] for m in p1["media"]] == artisan.product_media_ids
        assert p1["price_vnd"] == 650000

        # Duplicate name generates collision-free slug (-2) and defaults cover to first photo
        create_2 = client.post(
            "/api/artisan/products",
            json={
                "category_id": tea_cat_id,
                "name_vi": "Ấm trà men lam vẽ sen",
                "description_vi": "Phiên bản ấm trà men lam vuốt tay thân tròn truyền thống.",
                "glaze_type": "men_lam",
                "price_vnd": 720000,
                "media_ids": [artisan.product_media_ids[0]],
            },
        )
        assert create_2.status_code == 201, create_2.text
        p2 = create_2.json()["data"]
        assert p2["slug"] == "am-tra-men-lam-ve-sen-2"
        assert p2["cover_media_id"] == artisan.product_media_ids[0]

        # List own products
        list_resp = client.get("/api/artisan/products")
        assert list_resp.status_code == 200
        assert list_resp.json()["meta"]["total"] == 2

        # Validation errors: price <= 0, bad glaze/name/desc/category, wrong media category
        bad_resp = client.post(
            "/api/artisan/products",
            json={
                "category_id": str(uuid.uuid4()),
                "name_vi": "A",
                "description_vi": "Ngắn",
                "glaze_type": "invalid_glaze",
                "price_vnd": 0,
                "media_ids": [artisan.workshop_media_id],
            },
        )
        assert bad_resp.status_code == 422
        errs = bad_resp.json()["meta"]["field_errors"]
        assert {
            "category_id",
            "name_vi",
            "description_vi",
            "glaze_type",
            "price_vnd",
            "media_ids",
        }.issubset(errs.keys())

        # PATCH: update fields, toggle is_published, reorder media, cover auto-fallback when removed
        patch_resp = client.patch(
            f"/api/artisan/products/{p1['id']}",
            json={
                "category_id": vase_cat_id,
                "price_vnd": 890000,
                "is_published": False,
                "media_ids": [artisan.product_media_ids[0]],
            },
        )
        assert patch_resp.status_code == 200, patch_resp.text
        updated = patch_resp.json()["data"]
        assert updated["category_slug"] == "binh-hoa"
        assert updated["price_vnd"] == 890000
        assert updated["is_published"] is False
        assert updated["cover_media_id"] == artisan.product_media_ids[0]

        # DELETE product
        del_resp = client.delete(f"/api/artisan/products/{p2['id']}")
        assert del_resp.status_code == 200
        assert del_resp.json()["data"]["slug"] == "am-tra-men-lam-ve-sen-2"

        after_list = client.get("/api/artisan/products")
        assert after_list.json()["meta"]["total"] == 1

    with _db_session(clean_auth_db) as db:
        actions = [
            log.action
            for log in db.scalars(select(AuditLog).order_by(AuditLog.created_at.asc())).all()
        ]
        assert AuditAction.PRODUCT_CREATED.value in actions
        assert AuditAction.PRODUCT_UPDATED.value in actions
        assert AuditAction.PRODUCT_DELETED.value in actions


def test_artisan_product_ownership_rbac_csrf_and_media_isolation(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    ws_a = _seed_artisan(
        clean_auth_db,
        email="artisan.a.prod@battrang.vn",
        slug="xuong-prod-a",
        name_vi="Xưởng A",
    )
    ws_b = _seed_artisan(
        clean_auth_db,
        email="artisan.b.prod@battrang.vn",
        slug="xuong-prod-b",
        name_vi="Xưởng B",
    )
    locked = _seed_artisan(
        clean_auth_db,
        email="artisan.locked.prod@battrang.vn",
        slug="xuong-prod-locked",
        name_vi="Xưởng Khoá",
        is_active=False,
    )
    _seed_user(
        clean_auth_db,
        email="buyer.prod@battrang.vn",
        full_name="Buyer Prod",
        role=UserRole.BUYER,
    )
    cat_id = _get_category_id(clean_auth_db, "coc-qua-tang")

    # Unauthenticated & Buyer blocked
    with make_client() as anon:
        assert anon.get("/api/artisan/products").status_code == 401
    with make_client() as buyer:
        _login(buyer, email="buyer.prod@battrang.vn")
        assert buyer.get("/api/artisan/products").status_code == 403

    # Locked workshop blocked
    with make_client() as locked_client:
        _login(locked_client, email=locked.email)
        assert locked_client.get("/api/artisan/products").status_code == 403

    # CSRF check on POST
    with make_client(auto_csrf=False) as no_csrf:
        no_csrf.get("/")
        token = no_csrf.cookies.get("vcraft_csrf") or ""
        assert (
            no_csrf.post(
                "/api/auth/login",
                json={"email": ws_a.email, "password": "ValidPassword1"},
                headers={"X-CSRF-Token": token},
            ).status_code
            == 200
        )
        csrf_fail = no_csrf.post(
            "/api/artisan/products",
            json={
                "category_id": cat_id,
                "name_vi": "Cốc men lam",
                "description_vi": "Cốc gốm thủ công Bát Tràng men lam.",
                "glaze_type": "men_lam",
                "price_vnd": 120000,
            },
        )
        assert csrf_fail.status_code == 403
        assert csrf_fail.json()["error"]["code"] == "CSRF_INVALID"

    # Artisan A attempts to forge workshop_id=ws_b -> server derives ws_a; foreign media -> 403
    with make_client() as client_a:
        _login(client_a, email=ws_a.email)
        foreign_media_resp = client_a.post(
            "/api/artisan/products",
            json={
                "category_id": cat_id,
                "name_vi": "Cốc dùng ảnh xưởng khác",
                "description_vi": "Thử gắn ảnh thuộc tài khoản nghệ nhân khác.",
                "glaze_type": "men_lam",
                "price_vnd": 150000,
                "media_ids": [ws_b.product_media_ids[0]],
            },
        )
        assert foreign_media_resp.status_code == 403

        created_a = client_a.post(
            "/api/artisan/products",
            json={
                "workshop_id": str(ws_b.workshop_id),
                "category_id": cat_id,
                "name_vi": "Cốc quà tặng Xưởng A",
                "description_vi": "Sản phẩm thuộc riêng Xưởng A dù client gửi workshop_id khác.",
                "glaze_type": "men_ngoc",
                "price_vnd": 180000,
            },
        )
        assert created_a.status_code == 201
        prod_a_id = created_a.json()["data"]["id"]
        assert created_a.json()["data"]["workshop_id"] == str(ws_a.workshop_id)

    # Artisan B cannot edit or delete Artisan A's product -> 403 Forbidden
    with make_client() as client_b:
        _login(client_b, email=ws_b.email)
        assert client_b.get("/api/artisan/products").json()["meta"]["total"] == 0
        assert (
            client_b.patch(
                f"/api/artisan/products/{prod_a_id}",
                json={"name_vi": "Chiếm quyền sửa"},
            ).status_code
            == 403
        )
        assert client_b.delete(f"/api/artisan/products/{prod_a_id}").status_code == 403


def test_artisan_products_ssr_page_sidebar_guards_and_bilingual_render(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    artisan = _seed_artisan(
        clean_auth_db,
        email="artisan.ssr.prod@battrang.vn",
        slug="xuong-ssr-prod",
        name_vi="Xưởng SSR Sản Phẩm",
    )
    _seed_user(
        clean_auth_db,
        email="buyer.ssr.prod@battrang.vn",
        full_name="Buyer SSR",
        role=UserRole.BUYER,
    )

    with make_client() as anon:
        r_anon = anon.get("/nghe-nhan/san-pham", follow_redirects=False)
        assert r_anon.status_code == 303
        assert r_anon.headers["location"] == "/dang-nhap?next=/nghe-nhan/san-pham"

    with make_client() as buyer:
        _login(buyer, email="buyer.ssr.prod@battrang.vn")
        assert buyer.get("/nghe-nhan/san-pham").status_code == 403

    with make_client() as client:
        _login(client, email=artisan.email)

        portal = client.get("/nghe-nhan")
        assert portal.status_code == 200
        assert 'href="/nghe-nhan/san-pham"' in portal.text

        vi_resp = client.get("/nghe-nhan/san-pham")
        assert vi_resp.status_code == 200
        vi_plain = vi_resp.text.replace("\u00a0", " ")
        assert "Quản lý sản phẩm | vCraft Bát Tràng" in vi_plain
        assert 'href="/nghe-nhan/san-pham"' in vi_resp.text
        assert "/static/js/media_uploader.js" in vi_resp.text
        assert "/static/js/artisan_products.js" in vi_resp.text
        assert "Ấm chén" in vi_plain
        assert "Men lam" in vi_plain

        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get("/nghe-nhan/san-pham")
        assert en_resp.status_code == 200
        en_plain = en_resp.text.replace("\u00a0", " ")
        assert "Manage Products | vCraft Bát Tràng" in en_plain
        assert "Tea Sets" in en_plain
        assert "Cobalt glaze" in en_plain
