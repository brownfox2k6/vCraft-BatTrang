"""Integration tests for public workshop directory, profile pages, and API (Issue #10)."""

import unicodedata
import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.auth import User, UserRole
from app.models.media import MediaAsset, MediaCategory
from app.models.workshop import (
    Workshop,
    WorkshopApplication,
    WorkshopApplicationStatus,
    WorkshopMedia,
    WorkshopMediaKind,
)
from tests.conftest import ClientFactory


@dataclass(frozen=True)
class SeededWorkshops:
    """Slugs and identifiers for seeded public/non-public workshops in test scenarios."""

    open_exp_slug: str
    fallback_slug: str
    unverified_slug: str
    locked_slug: str
    pending_app_slug: str
    rejected_app_slug: str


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
        size_bytes=42_000,
        thumb_path=f"{category.value}/{stem}_thumb.webp",
        medium_path=f"{category.value}/{stem}_medium.webp",
        large_path=f"{category.value}/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


def _seed_workshop_catalog(database_url: str) -> SeededWorkshops:
    """Seed verified, fallback, unverified, locked workshops plus pending/rejected applications."""
    hasher = Argon2PasswordHasher()
    password_hash = hasher.hash("ValidPassword1")
    engine = create_engine(database_url)
    try:
        with Session(engine) as db:
            # 1. Verified + active workshop with full VI/EN fields, cover, 2 gallery photos, 1 cert
            owner_a = User(
                email="hung.menlam@battrang.vn",
                full_name="Nguyễn Văn Hùng",
                password_hash=password_hash,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add(owner_a)
            db.flush()
            gallery_a1 = _create_media_asset(
                db,
                owner_user_id=owner_a.id,
                category=MediaCategory.WORKSHOP,
                stem="menlam_1",
            )
            gallery_a2 = _create_media_asset(
                db,
                owner_user_id=owner_a.id,
                category=MediaCategory.WORKSHOP,
                stem="menlam_2",
            )
            cert_a1 = _create_media_asset(
                db,
                owner_user_id=owner_a.id,
                category=MediaCategory.CERTIFICATE,
                stem="menlam_cert",
            )
            ws_a = Workshop(
                owner_user_id=owner_a.id,
                slug="xuong-men-lam-co",
                name_vi="Xưởng Gốm Men Lam Cổ",
                name_en="Heritage Cobalt Workshop",
                tagline_vi="Bốn đời giữ lửa lò men lam truyền thống",
                tagline_en="Four generations of hand-painted cobalt glaze",
                artisan_name="Nghệ nhân Nguyễn Văn Hùng",
                phone="0912 345 678",
                address_vi="Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
                address_en="Hamlet 3, Bát Tràng Commune, Hanoi",
                history_vi="Gia đình gìn giữ kỹ thuật vẽ tay men lam tại Xã Bát Tràng từ năm 1938.",
                history_en="Our family has preserved hand-painted cobalt glazing since 1938.",
                opening_hours="08:00 - 17:30",
                is_open_now=True,
                has_experience=True,
                experience_desc_vi="Trải nghiệm vuốt bàn xoay và vẽ men lam cùng nghệ nhân.",
                experience_desc_en="Hands-on pottery wheel throwing and cobalt brushwork.",
                latitude=Decimal("20.977200"),
                longitude=Decimal("105.914500"),
                cover_media_id=gallery_a1.id,
                is_verified=True,
                is_active=True,
            )
            db.add(ws_a)
            db.flush()
            db.add_all(
                [
                    WorkshopMedia(
                        workshop_id=ws_a.id,
                        media_asset_id=gallery_a1.id,
                        kind=WorkshopMediaKind.GALLERY.value,
                        sort_order=0,
                    ),
                    WorkshopMedia(
                        workshop_id=ws_a.id,
                        media_asset_id=gallery_a2.id,
                        kind=WorkshopMediaKind.GALLERY.value,
                        sort_order=1,
                    ),
                    WorkshopMedia(
                        workshop_id=ws_a.id,
                        media_asset_id=cert_a1.id,
                        kind=WorkshopMediaKind.CERTIFICATE.value,
                        sort_order=0,
                    ),
                ]
            )

            # 2. Verified + active workshop with VI-only fields (tests localize() fallback in EN)
            owner_b = User(
                email="mai.menran@battrang.vn",
                full_name="Trần Thị Mai",
                password_hash=password_hash,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add(owner_b)
            db.flush()
            gallery_b1 = _create_media_asset(
                db,
                owner_user_id=owner_b.id,
                category=MediaCategory.WORKSHOP,
                stem="menran_1",
            )
            ws_b = Workshop(
                owner_user_id=owner_b.id,
                slug="xuong-men-ran-binh-an",
                name_vi="Xưởng Men Rạn Bình An",
                name_en=None,
                tagline_vi="Men rạn giả cổ chế tác thủ công",
                tagline_en=None,
                artisan_name="Nghệ nhân Trần Thị Mai",
                phone="0988 222 333",
                address_vi="Xóm 5, Xã Bát Tràng, Thành phố Hà Nội",
                address_en=None,
                history_vi="Chuyên bình hút lộc và đồ thờ men rạn cổ tại Xã Bát Tràng.",
                history_en=None,
                opening_hours="08:30 - 17:00",
                is_open_now=False,
                has_experience=False,
                experience_desc_vi=None,
                experience_desc_en=None,
                latitude=Decimal("20.978100"),
                longitude=Decimal("105.915200"),
                cover_media_id=gallery_b1.id,
                is_verified=True,
                is_active=True,
            )
            db.add(ws_b)
            db.flush()
            db.add(
                WorkshopMedia(
                    workshop_id=ws_b.id,
                    media_asset_id=gallery_b1.id,
                    kind=WorkshopMediaKind.GALLERY.value,
                    sort_order=0,
                )
            )

            # 3. Unverified workshop (must NEVER leak publicly)
            owner_unverified = User(
                email="unverified@battrang.vn",
                full_name="Lê Văn Chờ",
                password_hash=password_hash,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add(owner_unverified)
            db.flush()
            db.add(
                Workshop(
                    owner_user_id=owner_unverified.id,
                    slug="xuong-chua-xac-minh",
                    name_vi="Xưởng Chưa Xác Minh",
                    artisan_name="Lê Văn Chờ",
                    phone="0901 000 111",
                    address_vi="Xóm 1, Xã Bát Tràng, Thành phố Hà Nội",
                    history_vi="Xưởng chưa hoàn tất xác minh Ban Quản lý.",
                    opening_hours="08:00 - 17:00",
                    is_verified=False,
                    is_active=True,
                )
            )

            # 4. Locked workshop (is_active=False -> must NEVER leak publicly)
            owner_locked = User(
                email="locked@battrang.vn",
                full_name="Phạm Văn Khoá",
                password_hash=password_hash,
                role=UserRole.ARTISAN.value,
                is_active=False,
            )
            db.add(owner_locked)
            db.flush()
            db.add(
                Workshop(
                    owner_user_id=owner_locked.id,
                    slug="xuong-bi-khoa",
                    name_vi="Xưởng Bị Khoá",
                    artisan_name="Phạm Văn Khoá",
                    phone="0902 000 222",
                    address_vi="Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
                    history_vi="Xưởng đang tạm khoá bởi Ban Quản lý.",
                    opening_hours="08:00 - 17:00",
                    is_verified=True,
                    is_active=False,
                    locked_reason="Tạm khoá kiểm tra chất lượng",
                )
            )

            # 5. Pending and Rejected applications (must NEVER appear publicly)
            owner_pending = User(
                email="pending.app@battrang.vn",
                full_name="Ngô Thị Đợi",
                password_hash=password_hash,
                role=UserRole.ARTISAN.value,
                is_active=False,
            )
            owner_rejected = User(
                email="rejected.app@battrang.vn",
                full_name="Đỗ Văn Từ Chối",
                password_hash=password_hash,
                role=UserRole.ARTISAN.value,
                is_active=False,
            )
            db.add_all([owner_pending, owner_rejected])
            db.flush()
            db.add_all(
                [
                    WorkshopApplication(
                        application_code="APP-901",
                        user_id=owner_pending.id,
                        proposed_slug="xuong-cho-duyet",
                        name_vi="Xưởng Chờ Duyệt",
                        artisan_name="Ngô Thị Đợi",
                        phone="0903 000 333",
                        address_vi="Xóm 4, Xã Bát Tràng, Thành phố Hà Nội",
                        history_vi="Hồ sơ đang chờ Ban Quản lý xét duyệt.",
                        opening_hours="08:00 - 17:00",
                        status=WorkshopApplicationStatus.PENDING.value,
                    ),
                    WorkshopApplication(
                        application_code="APP-902",
                        user_id=owner_rejected.id,
                        proposed_slug="xuong-bi-tu-choi",
                        name_vi="Xưởng Bị Từ Chối",
                        artisan_name="Đỗ Văn Từ Chối",
                        phone="0904 000 444",
                        address_vi="Xóm 6, Xã Bát Tràng, Thành phố Hà Nội",
                        history_vi="Hồ sơ đã bị từ chối vì thiếu giấy tờ.",
                        opening_hours="08:00 - 17:00",
                        status=WorkshopApplicationStatus.REJECTED.value,
                    ),
                ]
            )
            db.commit()
    finally:
        engine.dispose()

    return SeededWorkshops(
        open_exp_slug="xuong-men-lam-co",
        fallback_slug="xuong-men-ran-binh-an",
        unverified_slug="xuong-chua-xac-minh",
        locked_slug="xuong-bi-khoa",
        pending_app_slug="xuong-cho-duyet",
        rejected_app_slug="xuong-bi-tu-choi",
    )


def test_public_workshops_api_filters_visibility_localizes_and_paginates(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_workshop_catalog(clean_auth_db)

    with make_client() as client:
        # Anonymous visitor sees ONLY verified + active workshops (no login required)
        vi_resp = client.get("/api/workshops")
        assert vi_resp.status_code == 200
        body = vi_resp.json()
        assert body["error"] is None
        assert body["meta"] == {"page": 1, "page_size": 12, "total": 2}

        slugs = [item["slug"] for item in body["data"]]
        assert set(slugs) == {seeded.open_exp_slug, seeded.fallback_slug}
        for hidden_slug in (
            seeded.unverified_slug,
            seeded.locked_slug,
            seeded.pending_app_slug,
            seeded.rejected_app_slug,
        ):
            assert hidden_slug not in slugs

        # Verify payload contract & absence of sensitive owner fields
        by_slug = {item["slug"]: item for item in body["data"]}
        ws_a = by_slug[seeded.open_exp_slug]
        assert ws_a["name"] == "Xưởng Gốm Men Lam Cổ"
        assert ws_a["tagline"] == "Bốn đời giữ lửa lò men lam truyền thống"
        assert ws_a["artisan_name"] == "Nghệ nhân Nguyễn Văn Hùng"
        assert ws_a["address"] == "Xóm 3, Xã Bát Tràng, Thành phố Hà Nội"
        assert ws_a["opening_hours"] == "08:00 - 17:30"
        assert ws_a["is_open_now"] is True
        assert ws_a["has_experience"] is True
        assert ws_a["latitude"] == 20.9772
        assert ws_a["longitude"] == 105.9145
        assert ws_a["cover_image"] == {
            "thumb_url": "/media/workshop/menlam_1_thumb.webp",
            "medium_url": "/media/workshop/menlam_1_medium.webp",
            "large_url": "/media/workshop/menlam_1_large.webp",
        }
        for sensitive_key in (
            "email",
            "owner_email",
            "password_hash",
            "user_id",
            "owner_user_id",
            "locked_reason",
        ):
            assert sensitive_key not in ws_a

        # English locale resolves EN fields and falls back to VI when EN is blank
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get("/api/workshops")
        assert en_resp.status_code == 200
        en_by_slug = {item["slug"]: item for item in en_resp.json()["data"]}
        assert en_by_slug[seeded.open_exp_slug]["name"] == "Heritage Cobalt Workshop"
        assert en_by_slug[seeded.open_exp_slug]["address"] == "Hamlet 3, Bát Tràng Commune, Hanoi"
        assert en_by_slug[seeded.fallback_slug]["name"] == "Xưởng Men Rạn Bình An"
        assert (
            en_by_slug[seeded.fallback_slug]["address"] == "Xóm 5, Xã Bát Tràng, Thành phố Hà Nội"
        )

        # Filtering by q, open_now, has_experience
        q_resp = client.get("/api/workshops", params={"q": "Cobalt"})
        assert q_resp.status_code == 200
        assert [item["slug"] for item in q_resp.json()["data"]] == [seeded.open_exp_slug]
        assert q_resp.json()["meta"]["total"] == 1

        open_resp = client.get("/api/workshops", params={"open_now": "true"})
        assert open_resp.status_code == 200
        assert [item["slug"] for item in open_resp.json()["data"]] == [seeded.open_exp_slug]

        exp_resp = client.get("/api/workshops", params={"has_experience": "true"})
        assert exp_resp.status_code == 200
        assert [item["slug"] for item in exp_resp.json()["data"]] == [seeded.open_exp_slug]

        closed_resp = client.get("/api/workshops", params={"open_now": "false"})
        assert closed_resp.status_code == 200
        assert [item["slug"] for item in closed_resp.json()["data"]] == [seeded.fallback_slug]

        # Empty query strings fall back cleanly to defaults (no 422)
        empty_params_resp = client.get(
            "/api/workshops",
            params={
                "q": "",
                "open_now": "",
                "has_experience": "",
                "page": "",
                "page_size": "",
            },
        )
        assert empty_params_resp.status_code == 200
        assert empty_params_resp.json()["meta"] == {
            "page": 1,
            "page_size": 12,
            "total": 2,
        }

        # Pagination
        p1 = client.get("/api/workshops", params={"page": 1, "page_size": 1})
        p2 = client.get("/api/workshops", params={"page": 2, "page_size": 1})
        assert p1.status_code == 200 and p2.status_code == 200
        assert p1.json()["meta"] == {"page": 1, "page_size": 1, "total": 2}
        assert p2.json()["meta"] == {"page": 2, "page_size": 1, "total": 2}
        assert len(p1.json()["data"]) == 1 and len(p2.json()["data"]) == 1
        assert p1.json()["data"][0]["slug"] != p2.json()["data"][0]["slug"]


def test_public_workshops_supports_accent_insensitive_nfd_and_escapes_wildcards(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_workshop_catalog(clean_auth_db)

    with make_client() as client:
        for query in (
            "xuong gom men lam",
            "NGUYEN VAN HUNG",
            unicodedata.normalize("NFD", "Xưởng Gốm Men Lam"),
        ):
            resp = client.get("/api/workshops", params={"q": query})
            assert resp.status_code == 200, query
            assert [item["slug"] for item in resp.json()["data"]] == [seeded.open_exp_slug]

        for query in (
            "MEN RAN BINH AN",
            "men ran gia co",
            "tran thi mai",
            unicodedata.normalize("NFD", "Men rạn giả cổ"),
        ):
            resp = client.get("/api/workshops", params={"q": query})
            assert resp.status_code == 200, query
            assert [item["slug"] for item in resp.json()["data"]] == [seeded.fallback_slug]

        ssr = client.get("/xuong", params={"q": "men ran binh an"})
        assert ssr.status_code == 200
        assert "Xưởng Men Rạn Bình An" in ssr.text.replace("\u00a0", " ")

        for wildcard in ("%", "_", "\\"):
            resp = client.get("/api/workshops", params={"q": wildcard})
            assert resp.status_code == 200, wildcard
            assert resp.json()["data"] == []


def test_public_workshops_directory_ssr_renders_verified_cards_filters_and_bilingual_fallback(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_workshop_catalog(clean_auth_db)

    with make_client() as client:
        vi_resp = client.get("/xuong")
        assert vi_resp.status_code == 200
        assert vi_resp.headers["content-type"].startswith("text/html")
        vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
        assert "cookie" in vary_values

        vi_html = vi_resp.text
        vi_plain = vi_html.replace("\u00a0", " ")
        assert "Xưởng Gốm Men Lam Cổ" in vi_plain
        assert "Xưởng Men Rạn Bình An" in vi_plain
        assert "Xưởng đã xác minh" in vi_plain
        assert f'href="/xuong/{seeded.open_exp_slug}"' in vi_html
        assert f'href="/xuong/{seeded.fallback_slug}"' in vi_html
        assert 'srcset="/media/workshop/menlam_1_thumb.webp 400w,' in vi_html
        assert 'loading="lazy"' in vi_html

        # Must never leak unverified, locked, pending, or rejected records or owner email
        for hidden in (
            "Xưởng Chưa Xác Minh",
            "Xưởng Bị Khoá",
            "Xưởng Chờ Duyệt",
            "Xưởng Bị Từ Chối",
            "hung.menlam@battrang.vn",
            seeded.locked_slug,
        ):
            assert hidden not in vi_plain

        # Filtering on SSR /xuong
        filtered = client.get("/xuong", params={"open_now": "true", "has_experience": "true"})
        assert filtered.status_code == 200
        assert "Xưởng Gốm Men Lam Cổ" in filtered.text
        assert "Xưởng Men Rạn Bình An" not in filtered.text

        # Empty state when search matches nothing
        empty = client.get("/xuong", params={"q": "khong-ton-tai-xyz"})
        assert empty.status_code == 200
        assert "Xưởng Gốm Men Lam Cổ" not in empty.text
        assert 'href="/xuong"' in empty.text

        # English mode localizes EN workshop & falls back to VI for VI-only workshop
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get("/xuong")
        assert en_resp.status_code == 200
        en_plain = en_resp.text.replace("\u00a0", " ")
        assert "Verified Workshop" in en_plain
        assert "Heritage Cobalt Workshop" in en_plain
        assert "Bát Tràng Commune, Hanoi" in en_plain
        assert "Xưởng Men Rạn Bình An" in en_plain
        assert "Xóm 5, Xã Bát Tràng, Thành phố Hà Nội" in en_plain


def test_public_workshop_detail_renders_full_profile_gallery_certificates_and_fallback(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_workshop_catalog(clean_auth_db)

    with make_client() as client:
        # Vietnamese full profile
        vi_resp = client.get(f"/xuong/{seeded.open_exp_slug}")
        assert vi_resp.status_code == 200
        vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
        assert "cookie" in vary_values

        vi_html = vi_resp.text
        vi_plain = vi_html.replace("\u00a0", " ")
        assert "<title>Xưởng Gốm Men Lam Cổ | vCraft Bát Tràng</title>" in vi_html
        assert "Xưởng đã xác minh" in vi_plain
        assert "Gia đình gìn giữ kỹ thuật vẽ tay men lam tại Xã Bát Tràng từ năm 1938." in vi_plain
        assert "08:00 - 17:30" in vi_plain
        assert "0912 345 678" in vi_plain
        assert "Trải nghiệm vuốt bàn xoay và vẽ men lam cùng nghệ nhân." in vi_plain
        assert f'href="/ban-do?workshop={seeded.open_exp_slug}"' in vi_html
        assert "/media/workshop/menlam_1_large.webp" in vi_html
        assert "/media/workshop/menlam_2_large.webp" in vi_html
        assert "/media/certificate/menlam_cert_large.webp" in vi_html
        assert "Tác phẩm của xưởng" in vi_plain
        assert 'id="workshop-products-section"' in vi_html
        assert "/static/js/workshop_gallery.js" in vi_html
        assert "hung.menlam@battrang.vn" not in vi_html

        # English full profile + fallback workshop
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get(f"/xuong/{seeded.open_exp_slug}")
        assert en_resp.status_code == 200
        en_plain = en_resp.text.replace("\u00a0", " ")
        assert "<title>Heritage Cobalt Workshop | vCraft Bát Tràng</title>" in en_resp.text
        assert "Verified Workshop" in en_plain
        assert "Our family has preserved hand-painted cobalt glazing since 1938." in en_plain
        assert "Hands-on pottery wheel throwing and cobalt brushwork." in en_plain
        assert "Workshop Ceramics" in en_plain

        fallback_resp = client.get(f"/xuong/{seeded.fallback_slug}")
        assert fallback_resp.status_code == 200
        fallback_plain = fallback_resp.text.replace("\u00a0", " ")
        assert "Xưởng Men Rạn Bình An" in fallback_plain
        assert "Chuyên bình hút lộc và đồ thờ men rạn cổ tại Xã Bát Tràng." in fallback_plain


def test_public_workshop_detail_returns_uniform_bilingual_404_for_hidden_or_missing_slugs(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_workshop_catalog(clean_auth_db)
    hidden_slugs = [
        "khong-ton-tai-abc",
        seeded.unverified_slug,
        seeded.locked_slug,
        seeded.pending_app_slug,
        seeded.rejected_app_slug,
    ]

    with make_client() as client:
        for lang, expected_heading in (
            ("vi", "Không tìm thấy hồ sơ xưởng gốm"),
            ("en", "Workshop Profile Not Found"),
        ):
            client.cookies.set(LANG_COOKIE_NAME, lang)
            rendered_bodies: list[str] = []
            for slug in hidden_slugs:
                resp = client.get(f"/xuong/{slug}")
                assert resp.status_code == 404
                vary_values = [
                    v.strip().lower() for v in resp.headers.get("vary", "").split(",") if v
                ]
                assert "cookie" in vary_values
                plain = resp.text.replace("\u00a0", " ")
                assert "404" in plain
                assert expected_heading in plain
                assert 'href="/xuong"' in resp.text
                assert "Tạm khoá kiểm tra chất lượng" not in plain
                assert "Xưởng Bị Khoá" not in plain
                assert "Xưởng Chưa Xác Minh" not in plain
                assert "Xưởng Chờ Duyệt" not in plain
                assert "Xưởng Bị Từ Chối" not in plain
                # Normalize CSRF token & current_url hidden input to verify identical 404 copy
                rendered_bodies.append(plain.split("<main", 1)[1].split("</main>", 1)[0])

            # All 5 responses MUST have identical <main> content (no status enumeration leak)
            assert len(set(rendered_bodies)) == 1
