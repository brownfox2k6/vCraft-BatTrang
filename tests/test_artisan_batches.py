"""Integration tests for Artisan ProductionBatch & BatchMilestone CRUD (Issue #22)."""

import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.models.audit import AuditLog
from app.models.auth import User, UserRole
from app.models.batch import BatchMilestone, BatchProduct
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category, GlazeType, Product
from app.models.workshop import Workshop
from tests.conftest import ClientFactory


@contextmanager
def _db_session(db_url: str) -> Iterator[Session]:
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


def _create_media(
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
        size_bytes=28_000,
        thumb_path=f"{category.value}/{stem}_thumb.webp",
        medium_path=f"{category.value}/{stem}_medium.webp",
        large_path=f"{category.value}/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


@dataclass(frozen=True)
class SeededArtisanStudio:
    """Seeded Artisan account with verified workshop, products, and milestone media."""

    user_id: uuid.UUID
    workshop_id: uuid.UUID
    email: str
    slug: str
    product_ids: tuple[str, str]
    milestone_media_ids: tuple[str, str]
    certificate_media_id: str


def _seed_studio(
    db_url: str,
    *,
    email: str,
    slug: str,
    name_vi: str,
    is_verified: bool = True,
) -> SeededArtisanStudio:
    pw = Argon2PasswordHasher().hash("ValidPassword1")
    with _db_session(db_url) as db:
        am_chen = db.scalar(select(Category).where(Category.slug == "am-chen"))
        assert am_chen is not None

        user = User(
            email=email,
            full_name=f"Nghệ nhân {name_vi}",
            password_hash=pw,
            role=UserRole.ARTISAN.value,
            is_active=True,
        )
        db.add(user)
        db.flush()

        ws = Workshop(
            owner_user_id=user.id,
            slug=slug,
            name_vi=name_vi,
            name_en=f"{name_vi} EN",
            artisan_name=user.full_name,
            phone="0912345678",
            address_vi="Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
            address_en="Hamlet 3, Bát Tràng Commune, Hanoi",
            history_vi="Gia đình giữ lửa lò gốm truyền thống tại Xã Bát Tràng.",
            opening_hours="08:00 - 17:30",
            is_verified=is_verified,
            is_active=True,
        )
        db.add(ws)
        db.flush()

        p1 = Product(
            workshop_id=ws.id,
            category_id=am_chen.id,
            slug=f"{slug}-am-sen-1",
            name_vi=f"Ấm trà sen {slug} 1",
            name_en=f"Lotus Tea Set {slug} 1",
            description_vi="Tác phẩm ấm trà men lam vẽ tay thủ công.",
            glaze_type=GlazeType.MEN_LAM.value,
            price_vnd=1_200_000,
            is_published=True,
        )
        p2 = Product(
            workshop_id=ws.id,
            category_id=am_chen.id,
            slug=f"{slug}-am-sen-2",
            name_vi=f"Ấm trà sen {slug} 2",
            name_en=f"Lotus Tea Set {slug} 2",
            description_vi="Tác phẩm bình trà men rạn cổ truyền.",
            glaze_type=GlazeType.MEN_RAN.value,
            price_vnd=1_500_000,
            is_published=True,
        )
        db.add_all([p1, p2])
        db.flush()

        m1 = _create_media(
            db,
            owner_user_id=user.id,
            category=MediaCategory.MILESTONE,
            stem=f"{slug}_ms1",
        )
        m2 = _create_media(
            db,
            owner_user_id=user.id,
            category=MediaCategory.MILESTONE,
            stem=f"{slug}_ms2",
        )
        cert_media = _create_media(
            db,
            owner_user_id=user.id,
            category=MediaCategory.CERTIFICATE,
            stem=f"{slug}_cert",
        )
        db.commit()

        return SeededArtisanStudio(
            user_id=user.id,
            workshop_id=ws.id,
            email=email,
            slug=slug,
            product_ids=(str(p1.id), str(p2.id)),
            milestone_media_ids=(str(m1.id), str(m2.id)),
            certificate_media_id=str(cert_media.id),
        )


def _seed_buyer(db_url: str, *, email: str) -> None:
    pw = Argon2PasswordHasher().hash("ValidPassword1")
    with _db_session(db_url) as db:
        db.add(
            User(
                email=email,
                full_name="Người mua kiểm thử",
                password_hash=pw,
                role=UserRole.BUYER.value,
                is_active=True,
            )
        )
        db.commit()


def _login_and_get_csrf(client: TestClient, *, email: str) -> str:
    login_page = client.get("/dang-nhap")
    assert login_page.status_code == 200
    csrf_cookie = client.cookies.get("vcraft_csrf")
    assert csrf_cookie
    resp = client.post(
        "/api/auth/login",
        json={"email": email, "password": "ValidPassword1"},
        headers={"X-CSRF-Token": csrf_cookie},
    )
    assert resp.status_code == 200
    next_csrf = client.cookies.get("vcraft_csrf")
    assert next_csrf
    return next_csrf


def test_artisan_batch_crud_unique_code_validation_and_workshop_isolation(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    studio_a = _seed_studio(
        clean_auth_db,
        email="batch-a@battrang.vn",
        slug="xuong-lo-a",
        name_vi="Xưởng Gốm Lò A",
    )
    studio_b = _seed_studio(
        clean_auth_db,
        email="batch-b@battrang.vn",
        slug="xuong-lo-b",
        name_vi="Xưởng Gốm Lò B",
    )
    _seed_buyer(clean_auth_db, email="batch-buyer@battrang.vn")

    # Guest rejected with 401; Buyer rejected with 403
    with make_client() as guest:
        assert guest.get("/api/artisan/batches").status_code == 401

    with make_client() as buyer:
        _login_and_get_csrf(buyer, email="batch-buyer@battrang.vn")
        assert buyer.get("/api/artisan/batches").status_code == 403

    # Artisan A creates, lists, validates, updates, and deletes batches
    with make_client() as client_a:
        csrf_a = _login_and_get_csrf(client_a, email=studio_a.email)
        headers_a = {"X-CSRF-Token": csrf_a}

        assert client_a.get("/api/artisan/batches").json()["data"] == []

        # Create batch #1 with auto-generated unique BT-xxx code & 2 owned products
        create_1 = client_a.post(
            "/api/artisan/batches",
            json={
                "title_vi": "Lô nung men lam mùa xuân",
                "title_en": "Spring Cobalt Kiln Batch",
                "quantity": 30,
                "completed_quantity": 0,
                "status": "preparing",
                "hero_media_id": studio_a.milestone_media_ids[0],
                "product_ids": list(studio_a.product_ids),
            },
            headers=headers_a,
        )
        assert create_1.status_code == 201
        b1 = create_1.json()["data"]
        assert re.fullmatch(r"BT-\d{3,}", b1["batch_code"])
        assert b1["batch_type"] == "exhibition"
        assert b1["quantity"] == 30
        assert b1["completed_quantity"] == 0
        assert b1["status"] == "preparing"
        assert b1["hero_media"]["id"] == studio_a.milestone_media_ids[0]
        assert {p["id"] for p in b1["products"]} == set(studio_a.product_ids)

        # Create batch #2 -> gets a strictly distinct BT-xxx code
        create_2 = client_a.post(
            "/api/artisan/batches",
            json={
                "title_vi": "Lô men rạn thu đông",
                "quantity": 12,
                "status": "shaping",
                "product_ids": [studio_a.product_ids[0]],
            },
            headers=headers_a,
        )
        assert create_2.status_code == 201
        b2 = create_2.json()["data"]
        assert re.fullmatch(r"BT-\d{3,}", b2["batch_code"])
        assert b2["batch_code"] != b1["batch_code"]

        # Validation guards: quantity <= 0, completed_quantity > quantity, invalid status,
        # Unicode digit, invalid batch_code, duplicate batch_code, wrong media category
        bad_qty = client_a.post(
            "/api/artisan/batches",
            json={"title_vi": "Lô lỗi số lượng", "quantity": 0},
            headers=headers_a,
        )
        assert bad_qty.status_code == 422
        assert "\u00a0" not in bad_qty.text and "\u2011" not in bad_qty.text

        bad_unicode_qty = client_a.post(
            "/api/artisan/batches",
            json={"title_vi": "Lô ký tự đặc biệt", "quantity": "²"},
            headers=headers_a,
        )
        assert bad_unicode_qty.status_code == 422

        bad_completed = client_a.post(
            "/api/artisan/batches",
            json={
                "title_vi": "Lô vượt số lượng",
                "quantity": 10,
                "completed_quantity": 11,
            },
            headers=headers_a,
        )
        assert bad_completed.status_code == 422

        bad_status = client_a.post(
            "/api/artisan/batches",
            json={"title_vi": "Lô sai trạng thái", "quantity": 10, "status": "shipped"},
            headers=headers_a,
        )
        assert bad_status.status_code == 422

        bad_code = client_a.post(
            "/api/artisan/batches",
            json={"title_vi": "Lô sai mã", "batch_code": "BT---", "quantity": 10},
            headers=headers_a,
        )
        assert bad_code.status_code == 422

        dup_code = client_a.post(
            "/api/artisan/batches",
            json={
                "title_vi": "Lô trùng mã",
                "batch_code": b1["batch_code"],
                "quantity": 10,
            },
            headers=headers_a,
        )
        assert dup_code.status_code == 409
        assert "\u00a0" not in dup_code.text and "\u2011" not in dup_code.text

        wrong_category_media = client_a.post(
            "/api/artisan/batches",
            json={
                "title_vi": "Lô dùng ảnh chứng nhận",
                "quantity": 10,
                "hero_media_id": studio_a.certificate_media_id,
            },
            headers=headers_a,
        )
        assert wrong_category_media.status_code == 422

        # Cross-workshop ownership guards (403 Forbidden)
        foreign_prod = client_a.post(
            "/api/artisan/batches",
            json={
                "title_vi": "Lô gắn sản phẩm xưởng khác",
                "quantity": 10,
                "product_ids": [studio_b.product_ids[0]],
            },
            headers=headers_a,
        )
        assert foreign_prod.status_code == 403

        foreign_media = client_a.post(
            "/api/artisan/batches",
            json={
                "title_vi": "Lô dùng ảnh xưởng khác",
                "quantity": 10,
                "hero_media_id": studio_b.milestone_media_ids[0],
            },
            headers=headers_a,
        )
        assert foreign_media.status_code == 403

        # Artisan B cannot see, update, or delete Artisan A's batches
        with make_client() as client_b:
            csrf_b = _login_and_get_csrf(client_b, email=studio_b.email)
            headers_b = {"X-CSRF-Token": csrf_b}

            assert client_b.get("/api/artisan/batches").json()["data"] == []
            assert (
                client_b.patch(
                    f"/api/artisan/batches/{b1['id']}",
                    json={"title_vi": "Cố sửa lô xưởng khác"},
                    headers=headers_b,
                ).status_code
                == 403
            )
            assert (
                client_b.delete(
                    f"/api/artisan/batches/{b1['id']}",
                    headers=headers_b,
                ).status_code
                == 403
            )

        # Artisan A cannot attach foreign product on PATCH either
        patch_foreign_prod = client_a.patch(
            f"/api/artisan/batches/{b1['id']}",
            json={"product_ids": [studio_a.product_ids[0], studio_b.product_ids[0]]},
            headers=headers_a,
        )
        assert patch_foreign_prod.status_code == 403

        # Artisan A updates batch #1 to completed with completed_at & 1 product
        updated = client_a.patch(
            f"/api/artisan/batches/{b1['id']}",
            json={
                "title_vi": "Lô nung men lam mùa xuân (hoàn tất)",
                "status": "completed",
                "completed_quantity": 30,
                "completed_at": "2026-12-01",
                "product_ids": [studio_a.product_ids[0]],
            },
            headers=headers_a,
        )
        assert updated.status_code == 200
        b1_upd = updated.json()["data"]
        assert b1_upd["status"] == "completed"
        assert b1_upd["completed_quantity"] == 30
        assert b1_upd["completed_at"] == "2026-12-01"
        assert [p["id"] for p in b1_upd["products"]] == [studio_a.product_ids[0]]

        # Delete batch #2 (also verifies cascade cleanup of batch_products & milestones)
        ms_on_b2 = client_a.post(
            f"/api/artisan/batches/{b2['id']}/milestones",
            json={
                "milestone_date": "2026-11-15",
                "title_vi": "Mốc sẽ bị xoá theo lô",
                "description_vi": "Kiểm tra xoá cascade khi xoá lô sản xuất.",
            },
            headers=headers_a,
        )
        assert ms_on_b2.status_code == 201
        b2_ms_id = ms_on_b2.json()["data"]["id"]

        # Cross-batch milestone lookup returns 404
        assert (
            client_a.patch(
                f"/api/artisan/batches/{b1['id']}/milestones/{b2_ms_id}",
                json={"title_vi": "Sai lô"},
                headers=headers_a,
            ).status_code
            == 404
        )
        assert (
            client_a.delete(
                f"/api/artisan/batches/{b1['id']}/milestones/{b2_ms_id}",
                headers=headers_a,
            ).status_code
            == 404
        )

        deleted = client_a.delete(f"/api/artisan/batches/{b2['id']}", headers=headers_a)
        assert deleted.status_code == 200
        remaining = client_a.get("/api/artisan/batches").json()["data"]
        assert [item["id"] for item in remaining] == [b1["id"]]

    # Unverified workshop is blocked with 403 WORKSHOP_LOCKED
    unverified = _seed_studio(
        clean_auth_db,
        email="unverified-batch@battrang.vn",
        slug="xuong-chua-duyet",
        name_vi="Xưởng Chưa Duyệt",
        is_verified=False,
    )
    with make_client() as unverified_client:
        _login_and_get_csrf(unverified_client, email=unverified.email)
        locked = unverified_client.get("/api/artisan/batches")
        assert locked.status_code == 403
        assert locked.json()["error"]["code"] == "WORKSHOP_LOCKED"

    # Verify audit events recorded & cascade deletion cleaned up child rows
    with _db_session(clean_auth_db) as db:
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert "batch.created" in actions
        assert "batch.updated" in actions
        assert "batch.deleted" in actions
        assert (
            db.scalar(select(BatchProduct).where(BatchProduct.batch_id == uuid.UUID(b2["id"])))
            is None
        )
        assert (
            db.scalar(select(BatchMilestone).where(BatchMilestone.batch_id == uuid.UUID(b2["id"])))
            is None
        )


def test_artisan_batch_milestones_crud_ordering_i18n_and_isolation(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    studio_a = _seed_studio(
        clean_auth_db,
        email="ms-a@battrang.vn",
        slug="xuong-ms-a",
        name_vi="Xưởng Gốm Mốc A",
    )
    studio_b = _seed_studio(
        clean_auth_db,
        email="ms-b@battrang.vn",
        slug="xuong-ms-b",
        name_vi="Xưởng Gốm Mốc B",
    )

    with make_client() as client_a:
        csrf_a = _login_and_get_csrf(client_a, email=studio_a.email)
        headers_a = {"X-CSRF-Token": csrf_a}

        batch_resp = client_a.post(
            "/api/artisan/batches",
            json={"title_vi": "Lô vẽ sen mốc thời gian", "quantity": 20},
            headers=headers_a,
        )
        assert batch_resp.status_code == 201
        batch_id = batch_resp.json()["data"]["id"]

        # Create milestone 1 (bilingual + owned proof photo)
        ms1_resp = client_a.post(
            f"/api/artisan/batches/{batch_id}/milestones",
            json={
                "milestone_date": "2026-11-10",
                "title_vi": "Làm đất & tạo hình bàn xoay",
                "title_en": "Clay Preparation & Wheel Throwing",
                "description_vi": "Chọn đất sét trắng và vuốt phôi thủ công.",
                "description_en": "Selecting white clay and wheel-throwing vessels.",
                "media_asset_id": studio_a.milestone_media_ids[0],
            },
            headers=headers_a,
        )
        assert ms1_resp.status_code == 201
        ms1 = ms1_resp.json()["data"]
        assert ms1["milestone_date"] == "2026-11-10"
        assert ms1["milestone_date_display"] == "10/11/2026"
        assert ms1["media"]["id"] == studio_a.milestone_media_ids[0]
        assert ms1["sort_order"] == 0

        # Create milestone 2 (VI-only, no photo)
        ms2_resp = client_a.post(
            f"/api/artisan/batches/{batch_id}/milestones",
            json={
                "milestone_date": "2026-11-18",
                "title_vi": "Nung lò gas 1280 độ C",
                "description_vi": "Nung liên tục 18 giờ để men lam lên màu sâu.",
            },
            headers=headers_a,
        )
        assert ms2_resp.status_code == 201
        ms2 = ms2_resp.json()["data"]
        assert ms2["sort_order"] == 1
        assert ms2["media"] is None

        # Foreign media rejected with 403
        bad_media = client_a.post(
            f"/api/artisan/batches/{batch_id}/milestones",
            json={
                "milestone_date": "2026-11-19",
                "title_vi": "Mốc dùng ảnh xưởng khác",
                "description_vi": "Không được phép dùng ảnh tài khoản khác.",
                "media_asset_id": studio_b.milestone_media_ids[0],
            },
            headers=headers_a,
        )
        assert bad_media.status_code == 403

        # Reorder milestones via PATCH (ms2 -> 0, ms1 -> 1) and verify EN date formatting
        upd2 = client_a.patch(
            f"/api/artisan/batches/{batch_id}/milestones/{ms2['id']}",
            json={
                "sort_order": 0,
                "title_vi": "Vẽ men lam & nung 1280 độ C",
                "media_asset_id": studio_a.milestone_media_ids[1],
            },
            headers=headers_a,
        )
        assert upd2.status_code == 200
        assert upd2.json()["data"]["media"]["id"] == studio_a.milestone_media_ids[1]

        upd1 = client_a.patch(
            f"/api/artisan/batches/{batch_id}/milestones/{ms1['id']}",
            json={"sort_order": 1},
            headers=headers_a,
        )
        assert upd1.status_code == 200

        client_a.cookies.set("vcraft_lang", "en")
        listed = client_a.get("/api/artisan/batches").json()["data"][0]
        assert [m["id"] for m in listed["milestones"]] == [ms2["id"], ms1["id"]]
        assert listed["milestones"][1]["title"] == "Clay Preparation & Wheel Throwing"
        assert listed["milestones"][1]["milestone_date_display"] == "Nov 10, 2026"
        assert listed["milestones"][0]["title"] == "Vẽ men lam & nung 1280 độ C"

        # Artisan B cannot add, edit, or delete milestones on Artisan A's batch (403)
        with make_client() as client_b:
            csrf_b = _login_and_get_csrf(client_b, email=studio_b.email)
            headers_b = {"X-CSRF-Token": csrf_b}

            assert (
                client_b.post(
                    f"/api/artisan/batches/{batch_id}/milestones",
                    json={
                        "milestone_date": "2026-11-20",
                        "title_vi": "Xâm nhập",
                        "description_vi": "Không hợp lệ.",
                    },
                    headers=headers_b,
                ).status_code
                == 403
            )
            assert (
                client_b.patch(
                    f"/api/artisan/batches/{batch_id}/milestones/{ms1['id']}",
                    json={"title_vi": "Sửa trái phép"},
                    headers=headers_b,
                ).status_code
                == 403
            )
            assert (
                client_b.delete(
                    f"/api/artisan/batches/{batch_id}/milestones/{ms1['id']}",
                    headers=headers_b,
                ).status_code
                == 403
            )

        # Delete milestone 1
        del_ms1 = client_a.delete(
            f"/api/artisan/batches/{batch_id}/milestones/{ms1['id']}",
            headers=headers_a,
        )
        assert del_ms1.status_code == 200
        after_delete = client_a.get("/api/artisan/batches").json()["data"][0]
        assert [m["id"] for m in after_delete["milestones"]] == [ms2["id"]]

    with _db_session(clean_auth_db) as db:
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert "batch_milestone.created" in actions
        assert "batch_milestone.updated" in actions
        assert "batch_milestone.deleted" in actions


def test_artisan_batches_ssr_page_sidebar_rbac_and_bilingual(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    studio_a = _seed_studio(
        clean_auth_db,
        email="ssr-batch-a@battrang.vn",
        slug="xuong-ssr-a",
        name_vi="Xưởng SSR Lô A",
    )
    _seed_buyer(clean_auth_db, email="ssr-batch-buyer@battrang.vn")

    # Guest redirected to login; Buyer gets 403
    with make_client() as guest:
        resp = guest.get("/nghe-nhan/lo-san-xuat", follow_redirects=False)
        assert resp.status_code == 303
        assert "/dang-nhap" in resp.headers["location"]

    with make_client() as buyer:
        _login_and_get_csrf(buyer, email="ssr-batch-buyer@battrang.vn")
        assert buyer.get("/nghe-nhan/lo-san-xuat").status_code == 403

    # Artisan sees workspace shell, sidebar link, own products, and JS modules
    with make_client() as client_a:
        _login_and_get_csrf(client_a, email=studio_a.email)

        overview = client_a.get("/nghe-nhan")
        assert overview.status_code == 200
        assert 'href="/nghe-nhan/lo-san-xuat"' in overview.text

        vi_page = client_a.get("/nghe-nhan/lo-san-xuat")
        assert vi_page.status_code == 200
        vi_plain = vi_page.text.replace("\u00a0", " ")
        assert "Lô sản xuất | vCraft Bát Tràng" in vi_plain
        assert "data-artisan-batches-root" in vi_page.text
        assert "/static/js/artisan_batches.js" in vi_page.text
        assert studio_a.product_ids[0] in vi_page.text
        assert f"Ấm trà sen {studio_a.slug} 1" in vi_plain

        client_a.cookies.set("vcraft_lang", "en")
        en_page = client_a.get("/nghe-nhan/lo-san-xuat")
        assert en_page.status_code == 200
        en_plain = en_page.text.replace("\u00a0", " ")
        assert "Production Batches | vCraft Bát Tràng" in en_plain
        assert f"Lotus Tea Set {studio_a.slug} 1" in en_plain
