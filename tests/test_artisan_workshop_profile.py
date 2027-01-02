"""Integration tests for Artisan Workspace workshop profile management (Issue #11)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.audit import AuditLog
from app.models.auth import User, UserRole
from app.models.media import MediaAsset, MediaCategory
from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind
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
        size_bytes=36_000,
        thumb_path=f"{category.value}/{stem}_thumb.webp",
        medium_path=f"{category.value}/{stem}_medium.webp",
        large_path=f"{category.value}/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


def _seed_user(
    db_url: str,
    *,
    email: str,
    full_name: str,
    role: UserRole,
    password: str = "ValidPassword1",
    is_active: bool = True,
) -> uuid.UUID:
    hasher = Argon2PasswordHasher()
    with _db_session(db_url) as db:
        user = User(
            email=email,
            full_name=full_name,
            password_hash=hasher.hash(password),
            role=role.value,
            is_active=is_active,
        )
        db.add(user)
        db.commit()
        return user.id


@dataclass(frozen=True)
class SeededArtisanWorkshop:
    """Identifiers and seeded media IDs for an artisan workshop fixture."""

    user_id: uuid.UUID
    workshop_id: uuid.UUID
    slug: str
    email: str
    gallery_ids: list[str]
    certificate_ids: list[str]
    cover_media_id: str | None


def _seed_artisan_workshop(
    db_url: str,
    *,
    email: str,
    artisan_name: str,
    slug: str,
    name_vi: str,
    name_en: str | None = None,
    with_media: bool = True,
    workshop_active: bool = True,
    user_active: bool = True,
) -> SeededArtisanWorkshop:
    hasher = Argon2PasswordHasher()
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            user = User(
                email=email,
                full_name=artisan_name,
                password_hash=hasher.hash("ValidPassword1"),
                role=UserRole.ARTISAN.value,
                is_active=user_active,
            )
            db.add(user)
            db.flush()

            gallery_ids: list[uuid.UUID] = []
            certificate_ids: list[uuid.UUID] = []
            cover_id: uuid.UUID | None = None
            if with_media:
                g1 = _create_media_asset(
                    db,
                    owner_user_id=user.id,
                    category=MediaCategory.WORKSHOP,
                    stem=f"{slug}_g1",
                )
                g2 = _create_media_asset(
                    db,
                    owner_user_id=user.id,
                    category=MediaCategory.WORKSHOP,
                    stem=f"{slug}_g2",
                )
                c1 = _create_media_asset(
                    db,
                    owner_user_id=user.id,
                    category=MediaCategory.CERTIFICATE,
                    stem=f"{slug}_c1",
                )
                c2 = _create_media_asset(
                    db,
                    owner_user_id=user.id,
                    category=MediaCategory.CERTIFICATE,
                    stem=f"{slug}_c2",
                )
                gallery_ids = [g1.id, g2.id]
                certificate_ids = [c1.id, c2.id]
                cover_id = g2.id

            workshop = Workshop(
                owner_user_id=user.id,
                application_id=None,
                slug=slug,
                name_vi=name_vi,
                name_en=name_en,
                tagline_vi="Tinh hoa gốm gia truyền",
                tagline_en="Heritage family ceramics",
                artisan_name=artisan_name,
                phone="0912345678",
                address_vi="Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
                address_en="Hamlet 2, Bát Tràng Commune, Hanoi",
                history_vi="Gia đình gắn bó với nghề gốm thủ công tại Xã Bát Tràng qua bốn thế hệ.",
                history_en="Four generations of traditional ceramic craft in Bát Tràng Commune.",
                opening_hours="08:00 - 17:30",
                is_open_now=True,
                has_experience=True,
                experience_desc_vi="Trải nghiệm vuốt gốm bàn xoay truyền thống.",
                experience_desc_en="Hands-on pottery wheel throwing experience.",
                latitude=Decimal("20.977100"),
                longitude=Decimal("105.914200"),
                cover_media_id=cover_id,
                is_verified=True,
                is_active=workshop_active,
            )
            db.add(workshop)
            db.flush()

            # Insert out of order to verify sort_order ordering is respected
            if len(gallery_ids) == 2:
                db.add_all(
                    [
                        WorkshopMedia(
                            workshop_id=workshop.id,
                            media_asset_id=gallery_ids[1],
                            kind=WorkshopMediaKind.GALLERY.value,
                            sort_order=1,
                        ),
                        WorkshopMedia(
                            workshop_id=workshop.id,
                            media_asset_id=gallery_ids[0],
                            kind=WorkshopMediaKind.GALLERY.value,
                            sort_order=0,
                        ),
                    ]
                )
            if len(certificate_ids) == 2:
                db.add_all(
                    [
                        WorkshopMedia(
                            workshop_id=workshop.id,
                            media_asset_id=certificate_ids[1],
                            kind=WorkshopMediaKind.CERTIFICATE.value,
                            sort_order=1,
                        ),
                        WorkshopMedia(
                            workshop_id=workshop.id,
                            media_asset_id=certificate_ids[0],
                            kind=WorkshopMediaKind.CERTIFICATE.value,
                            sort_order=0,
                        ),
                    ]
                )

            db.commit()
            return SeededArtisanWorkshop(
                user_id=user.id,
                workshop_id=workshop.id,
                slug=slug,
                email=email,
                gallery_ids=[str(uid) for uid in gallery_ids],
                certificate_ids=[str(uid) for uid in certificate_ids],
                cover_media_id=str(cover_id) if cover_id else None,
            )
    finally:
        engine.dispose()


def _login(client: TestClient, *, email: str, password: str = "ValidPassword1") -> None:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text


def test_get_artisan_workshop_profile_guards_and_ordered_media(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.profile@battrang.vn",
        artisan_name="Nguyễn Văn Minh",
        slug="xuong-minh-gia",
        name_vi="Xưởng Gốm Minh Gia",
        name_en="Minh Gia Ceramic Studio",
    )
    _seed_user(
        clean_auth_db,
        email="buyer.profile@battrang.vn",
        full_name="Khách Hàng A",
        role=UserRole.BUYER,
    )
    _seed_user(
        clean_auth_db,
        email="admin.profile@battrang.vn",
        full_name="Ban Quản Lý",
        role=UserRole.ADMIN,
    )
    _seed_user(
        clean_auth_db,
        email="artisan.noworkshop@battrang.vn",
        full_name="Nghệ Nhân Chưa Có Xưởng",
        role=UserRole.ARTISAN,
    )
    _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.lockedws@battrang.vn",
        artisan_name="Nghệ Nhân Bị Khoá Xưởng",
        slug="xuong-bi-khoa",
        name_vi="Xưởng Bị Khoá",
        with_media=False,
        workshop_active=False,
        user_active=True,
    )

    with make_client() as anon:
        r_anon = anon.get("/api/artisan/workshop")
        assert r_anon.status_code == 401
        assert r_anon.json()["error"]["code"] == "UNAUTHENTICATED"

    with make_client() as buyer_client:
        _login(buyer_client, email="buyer.profile@battrang.vn")
        r_buyer = buyer_client.get("/api/artisan/workshop")
        assert r_buyer.status_code == 403
        assert r_buyer.json()["error"]["code"] == "FORBIDDEN"

    with make_client() as admin_client:
        _login(admin_client, email="admin.profile@battrang.vn")
        r_admin = admin_client.get("/api/artisan/workshop")
        assert r_admin.status_code == 403
        assert r_admin.json()["error"]["code"] == "FORBIDDEN"

    with make_client() as no_ws_client:
        _login(no_ws_client, email="artisan.noworkshop@battrang.vn")
        r_no_ws = no_ws_client.get("/api/artisan/workshop")
        assert r_no_ws.status_code == 404
        assert r_no_ws.json()["error"]["code"] == "WORKSHOP_NOT_FOUND"

    with make_client() as locked_ws_client:
        _login(locked_ws_client, email="artisan.lockedws@battrang.vn")
        r_locked = locked_ws_client.get("/api/artisan/workshop")
        assert r_locked.status_code == 403
        assert r_locked.json()["error"]["code"] == "WORKSHOP_LOCKED"

    with make_client() as artisan_client:
        _login(artisan_client, email="artisan.profile@battrang.vn")
        resp = artisan_client.get("/api/artisan/workshop")
        assert resp.status_code == 200
        body = resp.json()
        assert body["error"] is None
        data = body["data"]
        assert data["id"] == str(seeded.workshop_id)
        assert data["slug"] == "xuong-minh-gia"
        assert data["name_vi"] == "Xưởng Gốm Minh Gia"
        assert data["name_en"] == "Minh Gia Ceramic Studio"
        assert data["cover_media_id"] == seeded.cover_media_id
        assert [item["id"] for item in data["gallery_media"]] == seeded.gallery_ids
        assert [item["id"] for item in data["certificate_media"]] == seeded.certificate_ids
        assert data["gallery_media"][0]["thumb_url"].startswith("/media/")
        assert data["is_verified"] is True
        assert data["is_active"] is True


def test_patch_artisan_workshop_updates_profile_syncs_public_and_audits(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.sync@battrang.vn",
        artisan_name="Nguyễn Văn Minh",
        slug="xuong-minh-gia-sync",
        name_vi="Xưởng Gốm Minh Gia",
        name_en="Minh Gia Ceramic Studio",
    )
    user_id = seeded.user_id
    gallery_ids = seeded.gallery_ids
    cert_ids = seeded.certificate_ids

    # Seed a newly uploaded gallery photo owned by this artisan
    with _db_session(clean_auth_db) as db:
        extra_gallery = _create_media_asset(
            db,
            owner_user_id=user_id,
            category=MediaCategory.WORKSHOP,
            stem="minh_gia_new",
        )
        db.commit()
        extra_gallery_id = str(extra_gallery.id)

    # CSRF check: missing X-CSRF-Token must be rejected with 403 CSRF_INVALID
    with make_client(auto_csrf=False) as no_csrf_client:
        no_csrf_client.get("/")
        csrf_token = no_csrf_client.cookies.get("vcraft_csrf") or ""
        login_resp = no_csrf_client.post(
            "/api/auth/login",
            json={"email": "artisan.sync@battrang.vn", "password": "ValidPassword1"},
            headers={"X-CSRF-Token": csrf_token},
        )
        assert login_resp.status_code == 200
        csrf_resp = no_csrf_client.patch(
            "/api/artisan/workshop",
            json={"name_vi": "Xưởng Mới"},
        )
        assert csrf_resp.status_code == 403
        assert csrf_resp.json()["error"]["code"] == "CSRF_INVALID"

    reordered_gallery = [extra_gallery_id, gallery_ids[0]]
    reordered_certs = [cert_ids[1], cert_ids[0]]

    with make_client() as artisan_client:
        _login(artisan_client, email="artisan.sync@battrang.vn")
        patch_resp = artisan_client.patch(
            "/api/artisan/workshop",
            json={
                "name_vi": "Xưởng Gốm Men Rạn Minh Gia",
                "name_en": "Minh Gia Crackle Glaze Studio",
                "tagline_vi": "Men rạn cổ truyền bốn thế hệ",
                "tagline_en": "Four generations of crackle glaze",
                "artisan_name": "Nghệ nhân Ưu tú Nguyễn Văn Minh",
                "phone": "0988 112 233",
                "address_vi": "Xóm 5, Xã Bát Tràng, Thành phố Hà Nội",
                "address_en": "Hamlet 5, Bát Tràng Commune, Hanoi",
                "history_vi": (
                    "Gia đình lưu giữ công thức men rạn ngà truyền thống "
                    "tại Xã Bát Tràng từ năm 1945."
                ),
                "history_en": (
                    "Preserving ivory crackle glaze techniques in Bát Tràng Commune since 1945."
                ),
                "opening_hours": "07:30 - 18:00",
                "is_open_now": False,
                "has_experience": True,
                "experience_desc_vi": "Trải nghiệm nặn gốm và khắc hoa văn men rạn.",
                "experience_desc_en": "Hands-on clay sculpting and crackle glaze carving.",
                "latitude": "20.978500",
                "longitude": "105.915800",
                "cover_media_id": extra_gallery_id,
                "gallery_media_ids": reordered_gallery,
                "certificate_media_ids": reordered_certs,
            },
        )
        assert patch_resp.status_code == 200, patch_resp.text
        body = patch_resp.json()
        assert body["error"] is None
        data = body["data"]
        assert data["name_vi"] == "Xưởng Gốm Men Rạn Minh Gia"
        assert data["name_en"] == "Minh Gia Crackle Glaze Studio"
        assert data["is_open_now"] is False
        assert data["opening_hours"] == "07:30 - 18:00"
        assert data["latitude"] == 20.9785
        assert data["longitude"] == 105.9158
        assert data["cover_media_id"] == extra_gallery_id
        assert [item["id"] for item in data["gallery_media"]] == reordered_gallery
        assert [item["id"] for item in data["certificate_media"]] == reordered_certs

        # Partial update toggling is_open_now back to True without overwriting text fields
        toggle_resp = artisan_client.patch(
            "/api/artisan/workshop",
            json={"is_open_now": True, "has_experience": False},
        )
        assert toggle_resp.status_code == 200
        assert toggle_resp.json()["data"]["is_open_now"] is True
        assert toggle_resp.json()["data"]["has_experience"] is False
        assert toggle_resp.json()["data"]["name_vi"] == "Xưởng Gốm Men Rạn Minh Gia"

    # Verify audit log recorded WORKSHOP_PROFILE_UPDATED
    with _db_session(clean_auth_db) as db:
        logs = list(
            db.scalars(
                select(AuditLog)
                .where(AuditLog.action == AuditAction.WORKSHOP_PROFILE_UPDATED.value)
                .order_by(AuditLog.created_at.asc())
            ).all()
        )
        assert len(logs) == 2
        assert logs[0].actor_user_id == user_id
        assert logs[0].target_type == "workshop"
        assert logs[0].target_id == str(seeded.workshop_id)

    # Verify public pages & API reflect updates immediately in VI and EN
    with make_client() as public_client:
        api_list = public_client.get("/api/workshops")
        assert api_list.status_code == 200
        ws_item = api_list.json()["data"][0]
        assert ws_item["name"] == "Xưởng Gốm Men Rạn Minh Gia"
        assert ws_item["is_open_now"] is True
        assert ws_item["has_experience"] is False
        assert "minh_gia_new_thumb.webp" in ws_item["cover_image"]["thumb_url"]

        vi_detail = public_client.get("/xuong/xuong-minh-gia-sync")
        assert vi_detail.status_code == 200
        assert "Xưởng Gốm Men Rạn Minh Gia" in vi_detail.text
        assert "07:30 - 18:00" in vi_detail.text
        assert "0988 112 233" in vi_detail.text
        assert "minh_gia_new_large.webp" in vi_detail.text
        assert vi_detail.text.index("minh_gia_new_") < vi_detail.text.index(
            "xuong-minh-gia-sync_g1_"
        )
        assert vi_detail.text.index("xuong-minh-gia-sync_c2_") < vi_detail.text.index(
            "xuong-minh-gia-sync_c1_"
        )

        public_client.cookies.set(LANG_COOKIE_NAME, "en")
        en_detail = public_client.get("/xuong/xuong-minh-gia-sync")
        assert en_detail.status_code == 200
        assert "Minh Gia Crackle Glaze Studio" in en_detail.text
        assert "Four generations of crackle glaze" in en_detail.text


def test_patch_artisan_workshop_by_id_enforces_ownership_media_isolation_and_immutable_admin_fields(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    ws_a = _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.a@battrang.vn",
        artisan_name="Nghệ nhân A",
        slug="xuong-a",
        name_vi="Xưởng A",
    )
    ws_b = _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.b@battrang.vn",
        artisan_name="Nghệ nhân B",
        slug="xuong-b",
        name_vi="Xưởng B",
    )
    _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.locked@battrang.vn",
        artisan_name="Nghệ nhân Khoá",
        slug="xuong-locked-patch",
        name_vi="Xưởng Bị Khoá",
        with_media=False,
        workshop_active=False,
        user_active=True,
    )

    with make_client() as client_a:
        _login(client_a, email="artisan.a@battrang.vn")

        # Artisan A cannot update Artisan B's workshop by ID -> 403 Forbidden
        forbidden_ws = client_a.patch(
            f"/api/artisan/workshops/{ws_b.workshop_id}",
            json={"name_vi": "Xưởng B Bị Chiếm Quyền"},
        )
        assert forbidden_ws.status_code == 403
        assert forbidden_ws.json()["error"]["code"] == "FORBIDDEN"

        # Unknown workshop ID -> 404
        missing_ws = client_a.patch(
            f"/api/artisan/workshops/{uuid.uuid4()}",
            json={"name_vi": "Xưởng Không Tồn Tại"},
        )
        assert missing_ws.status_code == 404
        assert missing_ws.json()["error"]["code"] == "WORKSHOP_NOT_FOUND"

        # Foreign media_asset_id owned by Artisan B -> 403 Forbidden
        foreign_gallery = client_a.patch(
            f"/api/artisan/workshops/{ws_a.workshop_id}",
            json={"gallery_media_ids": [ws_b.gallery_ids[0]]},
        )
        assert foreign_gallery.status_code == 403
        assert foreign_gallery.json()["error"]["code"] == "FORBIDDEN"

        foreign_cover = client_a.patch(
            f"/api/artisan/workshops/{ws_a.workshop_id}",
            json={"cover_media_id": ws_b.gallery_ids[0]},
        )
        assert foreign_cover.status_code == 403
        assert foreign_cover.json()["error"]["code"] == "FORBIDDEN"

        # Artisan A updates own workshop by ID while attempting to mutate admin-only fields
        own_ok = client_a.patch(
            f"/api/artisan/workshops/{ws_a.workshop_id}",
            json={
                "name_vi": "Xưởng A Đã Cập Nhật",
                "is_verified": False,
                "is_active": False,
                "owner_user_id": str(ws_b.user_id),
                "slug": "hacked-slug",
            },
        )
        assert own_ok.status_code == 200, own_ok.text
        updated = own_ok.json()["data"]
        assert updated["name_vi"] == "Xưởng A Đã Cập Nhật"
        assert updated["is_verified"] is True
        assert updated["is_active"] is True
        assert updated["owner_user_id"] == str(ws_a.user_id)
        assert updated["slug"] == "xuong-a"

    # Locked workshop cannot self-reactivate or edit via PATCH
    with make_client() as locked_client:
        _login(locked_client, email="artisan.locked@battrang.vn")
        locked_patch = locked_client.patch(
            "/api/artisan/workshop",
            json={"name_vi": "Mở Lại Xưởng", "is_active": True},
        )
        assert locked_patch.status_code == 403
        assert locked_patch.json()["error"]["code"] == "WORKSHOP_LOCKED"

    # Confirm Artisan B's workshop remains untouched
    with make_client() as client_b:
        _login(client_b, email="artisan.b@battrang.vn")
        resp_b = client_b.get("/api/artisan/workshop")
        assert resp_b.status_code == 200
        assert resp_b.json()["data"]["name_vi"] == "Xưởng B"


def test_patch_artisan_workshop_validation_errors_and_cover_fallback(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.val@battrang.vn",
        artisan_name="Nghệ nhân Kiểm Tra",
        slug="xuong-kiem-tra",
        name_vi="Xưởng Kiểm Tra",
    )
    # Also seed a provisioned workshop with 0 initial photos
    _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.nomedia@battrang.vn",
        artisan_name="Nghệ nhân Không Ảnh",
        slug="xuong-khong-anh",
        name_vi="Xưởng Không Ảnh",
        with_media=False,
    )

    with make_client() as client:
        _login(client, email="artisan.val@battrang.vn")

        # Invalid required Vietnamese fields, phone, hours, coordinates
        bad_text = client.patch(
            "/api/artisan/workshop",
            json={
                "name_vi": "A",
                "artisan_name": " ",
                "phone": "123",
                "address_vi": "Bát",
                "history_vi": "Ngắn",
                "opening_hours": "8",
                "latitude": "95.0",
                "longitude": "190.0",
            },
        )
        assert bad_text.status_code == 422
        assert bad_text.json()["error"]["code"] == "VALIDATION_ERROR"
        field_errors = bad_text.json()["meta"]["field_errors"]
        assert set(field_errors.keys()) == {
            "name_vi",
            "artisan_name",
            "phone",
            "address_vi",
            "history_vi",
            "opening_hours",
            "latitude",
            "longitude",
        }

        # Unpaired coordinate rejected
        unpaired = client.patch(
            "/api/artisan/workshop",
            json={"latitude": "20.977000", "longitude": None},
        )
        assert unpaired.status_code == 422
        assert "latitude" in unpaired.json()["meta"]["field_errors"]
        assert "longitude" in unpaired.json()["meta"]["field_errors"]

        # Malformed UUID, nonexistent UUID, wrong category, cover not in gallery, >10 media
        bad_media = client.patch(
            "/api/artisan/workshop",
            json={
                "gallery_media_ids": ["not-a-uuid"],
                "certificate_media_ids": [str(uuid.uuid4())],
                "cover_media_id": seeded.certificate_ids[0],
            },
        )
        assert bad_media.status_code == 422
        media_errors = bad_media.json()["meta"]["field_errors"]
        assert "gallery_media_ids" in media_errors
        assert "certificate_media_ids" in media_errors
        assert "cover_media_id" in media_errors

        # Cover media ID that is a valid workshop asset but not included in gallery_media_ids
        orphan_cover = client.patch(
            "/api/artisan/workshop",
            json={
                "gallery_media_ids": [seeded.gallery_ids[0]],
                "cover_media_id": seeded.gallery_ids[1],
            },
        )
        assert orphan_cover.status_code == 422
        assert "cover_media_id" in orphan_cover.json()["meta"]["field_errors"]

        # Removing the active cover photo auto-falls back to the first remaining gallery photo
        fallback_resp = client.patch(
            "/api/artisan/workshop",
            json={"gallery_media_ids": [seeded.gallery_ids[0]]},
        )
        assert fallback_resp.status_code == 200
        assert fallback_resp.json()["data"]["cover_media_id"] == seeded.gallery_ids[0]

        # Clearing all gallery photos sets cover_media_id to None
        clear_resp = client.patch(
            "/api/artisan/workshop",
            json={"gallery_media_ids": [], "certificate_media_ids": []},
        )
        assert clear_resp.status_code == 200
        assert clear_resp.json()["data"]["cover_media_id"] is None
        assert clear_resp.json()["data"]["gallery_media"] == []
        assert clear_resp.json()["data"]["certificate_media"] == []

    # Admin-provisioned workshop without media can edit text fields cleanly
    with make_client() as no_media_client:
        _login(no_media_client, email="artisan.nomedia@battrang.vn")
        text_only = no_media_client.patch(
            "/api/artisan/workshop",
            json={
                "name_en": "No Media Workshop",
                "gallery_media_ids": [],
                "certificate_media_ids": [],
            },
        )
        assert text_only.status_code == 200
        assert text_only.json()["data"]["name_en"] == "No Media Workshop"


def test_artisan_workspace_profile_ssr_guards_sidebar_and_bilingual_render(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.ssr@battrang.vn",
        artisan_name="Nguyễn Văn Minh",
        slug="xuong-ssr-minh",
        name_vi="Xưởng Gốm Minh Gia SSR",
        name_en="Minh Gia Ceramic SSR",
    )
    _seed_user(
        clean_auth_db,
        email="buyer.ssr@battrang.vn",
        full_name="Khách SSR",
        role=UserRole.BUYER,
    )
    _seed_user(
        clean_auth_db,
        email="admin.ssr@battrang.vn",
        full_name="Quản Trị SSR",
        role=UserRole.ADMIN,
    )
    _seed_user(
        clean_auth_db,
        email="artisan.nows.ssr@battrang.vn",
        full_name="Chưa Có Xưởng",
        role=UserRole.ARTISAN,
    )
    _seed_artisan_workshop(
        clean_auth_db,
        email="artisan.locked.ssr@battrang.vn",
        artisan_name="Khoá SSR",
        slug="xuong-locked-ssr",
        name_vi="Xưởng Khoá SSR",
        with_media=False,
        workshop_active=False,
        user_active=True,
    )

    with make_client() as anon:
        r_anon = anon.get("/nghe-nhan/ho-so", follow_redirects=False)
        assert r_anon.status_code == 303
        assert r_anon.headers["location"] == "/dang-nhap?next=/nghe-nhan/ho-so"

    with make_client() as buyer_client:
        _login(buyer_client, email="buyer.ssr@battrang.vn")
        assert buyer_client.get("/nghe-nhan/ho-so").status_code == 403

    with make_client() as admin_client:
        _login(admin_client, email="admin.ssr@battrang.vn")
        assert admin_client.get("/nghe-nhan/ho-so").status_code == 403

    with make_client() as no_ws_client:
        _login(no_ws_client, email="artisan.nows.ssr@battrang.vn")
        assert no_ws_client.get("/nghe-nhan/ho-so").status_code == 404

    with make_client() as locked_client:
        _login(locked_client, email="artisan.locked.ssr@battrang.vn")
        assert locked_client.get("/nghe-nhan/ho-so").status_code == 403

    with make_client() as artisan_client:
        _login(artisan_client, email="artisan.ssr@battrang.vn")

        portal_resp = artisan_client.get("/nghe-nhan")
        assert portal_resp.status_code == 200
        assert 'href="/nghe-nhan"' in portal_resp.text
        assert 'href="/nghe-nhan/ho-so"' in portal_resp.text

        vi_resp = artisan_client.get("/nghe-nhan/ho-so")
        assert vi_resp.status_code == 200
        vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
        assert "cookie" in vary_values
        assert 'href="/nghe-nhan"' in vi_resp.text
        assert 'href="/nghe-nhan/ho-so"' in vi_resp.text
        assert 'href="/xuong/xuong-ssr-minh"' in vi_resp.text
        assert 'id="workshop-coord-picker"' in vi_resp.text
        assert "/static/vendor/leaflet/leaflet.css" in vi_resp.text
        assert "/static/vendor/leaflet/leaflet.js" in vi_resp.text
        assert "/static/js/coord_picker.js" in vi_resp.text
        assert "/static/data/battrang_boundary.geojson" in vi_resp.text
        assert 'data-lat-input="profile-latitude"' in vi_resp.text
        assert 'data-lng-input="profile-longitude"' in vi_resp.text
        assert "data-coord-reset-center" in vi_resp.text
        assert "data-coord-clear" in vi_resp.text
        assert "data-coord-warning" in vi_resp.text
        assert 'value="20.977100"' in vi_resp.text
        assert 'value="105.914200"' in vi_resp.text
        assert "Đặt về tâm Bát Tràng" in vi_resp.text.replace("\u00a0", " ")
        assert 'data-field-error="cover_media_id"' in vi_resp.text
        assert 'aria-label="Ngôn ngữ nội dung hồ sơ"' in vi_resp.text
        assert "Xưởng Gốm Minh Gia SSR" in vi_resp.text
        assert "Hồ sơ xưởng | vCraft Bát Tràng" in vi_resp.text

        artisan_client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = artisan_client.get("/nghe-nhan/ho-so")
        assert en_resp.status_code == 200
        assert '<html lang="en"' in en_resp.text
        assert "Workshop Profile | vCraft Bát Tràng" in en_resp.text
        assert "View public page" in en_resp.text
        assert "Reset to Bát Tràng Center" in en_resp.text.replace("\u00a0", " ")
        assert "Clear coordinates" in en_resp.text.replace("\u00a0", " ")
        assert "Minh Gia Ceramic SSR" in en_resp.text


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_artisan_patch_validates_normalizes_and_clears_coordinates(
    make_client: ClientFactory,
    clean_auth_db: str,
    lang: str,
) -> None:
    _seed_artisan_workshop(
        clean_auth_db,
        email=f"coord-artisan-{lang}@battrang.vn",
        artisan_name="Nghệ nhân Toạ Độ",
        slug=f"xuong-coord-{lang}",
        name_vi="Xưởng Toạ Độ",
        with_media=False,
    )

    with make_client() as client:
        client.cookies.set(LANG_COOKIE_NAME, lang)
        _login(client, email=f"coord-artisan-{lang}@battrang.vn")

        # Non-finite coordinates (NaN / Infinity) MUST return 422
        for bad_lat, bad_lng in (
            ("NaN", "105.9145"),
            ("20.9772", "Infinity"),
            ("-Infinity", "NaN"),
        ):
            resp = client.patch(
                "/api/artisan/workshop",
                json={"latitude": bad_lat, "longitude": bad_lng},
            )
            assert resp.status_code == 422
            field_errors = resp.json()["meta"]["field_errors"]
            assert "latitude" in field_errors or "longitude" in field_errors

        # Out-of-range coordinates MUST return 422
        oor = client.patch(
            "/api/artisan/workshop",
            json={"latitude": -90.000001, "longitude": 180.000001},
        )
        assert oor.status_code == 422
        assert "latitude" in oor.json()["meta"]["field_errors"]
        assert "longitude" in oor.json()["meta"]["field_errors"]

        # Clearing only one half of an existing coordinate pair MUST return 422
        half_clear = client.patch("/api/artisan/workshop", json={"latitude": None})
        assert half_clear.status_code == 422
        assert "latitude" in half_clear.json()["meta"]["field_errors"]
        assert "longitude" in half_clear.json()["meta"]["field_errors"]

        # Valid 7-decimal coordinates round cleanly to 6 decimal places
        rounded = client.patch(
            "/api/artisan/workshop",
            json={"latitude": "20.9772346", "longitude": "105.9145674"},
        )
        assert rounded.status_code == 200
        assert rounded.json()["data"]["latitude"] == pytest.approx(20.977235)
        assert rounded.json()["data"]["longitude"] == pytest.approx(105.914567)

        # Clearing both coordinates together succeeds
        cleared = client.patch(
            "/api/artisan/workshop",
            json={"latitude": None, "longitude": None},
        )
        assert cleared.status_code == 200
        assert cleared.json()["data"]["latitude"] is None
        assert cleared.json()["data"]["longitude"] is None

        # Setting only latitude when both are None MUST return 422
        half_set = client.patch("/api/artisan/workshop", json={"latitude": "20.9772"})
        assert half_set.status_code == 422
        assert "latitude" in half_set.json()["meta"]["field_errors"]
        assert "longitude" in half_set.json()["meta"]["field_errors"]
