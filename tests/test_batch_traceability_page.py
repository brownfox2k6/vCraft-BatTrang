"""Integration tests for public QR traceability landing page /lo-gom/{batch_code} (#24)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.models.auth import User, UserRole
from app.models.batch import (
    BatchMilestone,
    BatchProduct,
    BatchStatus,
    BatchType,
    ProductionBatch,
)
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category, GlazeType, Product
from app.models.workshop import Workshop
from app.repositories.batch_repository import BatchRepository
from app.repositories.media_repository import MediaRepository
from app.services.public_batch_service import PublicBatchService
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
        width=1200,
        height=900,
        size_bytes=42_000,
        thumb_path=f"{category.value}/{stem}_thumb.webp",
        medium_path=f"{category.value}/{stem}_medium.webp",
        large_path=f"{category.value}/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


@dataclass(frozen=True)
class SeededTraceFixture:
    """Seeded verified batch with milestones, photos, published/draft products, and hidden ones."""

    batch_code: str
    locked_batch_code: str
    unverified_batch_code: str
    workshop_slug: str
    published_product_slugs: tuple[str, str]
    draft_product_slug: str
    private_phone: str
    private_email: str


def _seed_trace_fixture(db_url: str) -> SeededTraceFixture:
    pw = Argon2PasswordHasher().hash("ValidPassword1")
    private_phone = "0999888777"
    private_email = "private-an-gom@battrang.vn"

    with _db_session(db_url) as db:
        am_chen = db.scalar(select(Category).where(Category.slug == "am-chen"))
        assert am_chen is not None

        user = User(
            email=private_email,
            full_name="Nghệ nhân An Gốm",
            password_hash=pw,
            role=UserRole.ARTISAN.value,
            is_active=True,
        )
        locked_user = User(
            email="locked-studio@battrang.vn",
            full_name="Nghệ nhân Xưởng Khoá",
            password_hash=pw,
            role=UserRole.ARTISAN.value,
            is_active=True,
        )
        unverified_user = User(
            email="unverified-studio@battrang.vn",
            full_name="Nghệ nhân Chưa Xác Minh",
            password_hash=pw,
            role=UserRole.ARTISAN.value,
            is_active=True,
        )
        db.add_all([user, locked_user, unverified_user])
        db.flush()

        ws = Workshop(
            owner_user_id=user.id,
            slug="xuong-an-gom",
            name_vi="Xưởng An Gốm",
            name_en="An Gom Ceramic Studio",
            tagline_vi="Gìn giữ đất, thổi hồn gốm Việt",
            tagline_en="Preserving clay, breathing life into Vietnamese ceramics",
            artisan_name=user.full_name,
            phone=private_phone,
            address_vi="Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
            address_en="Hamlet 2, Bát Tràng Commune, Hanoi",
            history_vi="Xưởng gốm gia truyền tại Xã Bát Tràng.",
            opening_hours="08:00 - 17:30",
            is_verified=True,
            is_active=True,
        )
        locked_ws = Workshop(
            owner_user_id=locked_user.id,
            slug="xuong-bi-khoa",
            name_vi="Xưởng Bị Khoá",
            artisan_name=locked_user.full_name,
            phone="0900111222",
            address_vi="Xóm 5, Xã Bát Tràng, Thành phố Hà Nội",
            history_vi="Xưởng tạm khoá.",
            opening_hours="08:00 - 17:00",
            is_verified=True,
            is_active=False,
        )
        unverified_ws = Workshop(
            owner_user_id=unverified_user.id,
            slug="xuong-chua-xac-minh",
            name_vi="Xưởng Chưa Xác Minh",
            artisan_name=unverified_user.full_name,
            phone="0900333444",
            address_vi="Xóm 6, Xã Bát Tràng, Thành phố Hà Nội",
            history_vi="Xưởng chưa được duyệt.",
            opening_hours="08:00 - 17:00",
            is_verified=False,
            is_active=True,
        )
        db.add_all([ws, locked_ws, unverified_ws])
        db.flush()

        hero_media = _create_media(
            db,
            owner_user_id=user.id,
            category=MediaCategory.MILESTONE,
            stem="bt026_hero",
        )
        ms1_media = _create_media(
            db,
            owner_user_id=user.id,
            category=MediaCategory.MILESTONE,
            stem="bt026_ms1",
        )
        ms2_media = _create_media(
            db,
            owner_user_id=user.id,
            category=MediaCategory.MILESTONE,
            stem="bt026_ms2",
        )
        prod_cover = _create_media(
            db,
            owner_user_id=user.id,
            category=MediaCategory.PRODUCT,
            stem="bt026_prod1",
        )

        p1 = Product(
            workshop_id=ws.id,
            category_id=am_chen.id,
            slug="bo-coc-men-lam-026",
            name_vi="Bộ cốc men lam vẽ sen",
            name_en="Hand-Painted Cobalt Lotus Mug Set",
            description_vi="Bộ cốc vẽ sen men lam thủ công.",
            glaze_type=GlazeType.MEN_LAM.value,
            price_vnd=1_250_000,
            cover_media_id=prod_cover.id,
            is_published=True,
        )
        p2 = Product(
            workshop_id=ws.id,
            category_id=am_chen.id,
            slug="am-tra-men-lam-026",
            name_vi="Ấm trà men lam cổ điển",
            name_en="Classic Cobalt Teapot",
            description_vi="Ấm trà nung cùng lô BT-026.",
            glaze_type=GlazeType.MEN_LAM.value,
            price_vnd=1_800_000,
            is_published=True,
        )
        p_draft = Product(
            workshop_id=ws.id,
            category_id=am_chen.id,
            slug="san-pham-nhap-an-026",
            name_vi="Sản phẩm nháp chưa công khai",
            description_vi="Chưa phát hành ra công chúng.",
            glaze_type=GlazeType.MEN_RAN.value,
            price_vnd=500_000,
            is_published=False,
        )
        db.add_all([p1, p2, p_draft])
        db.flush()

        batch = ProductionBatch(
            batch_code="BT-026",
            workshop_id=ws.id,
            batch_type=BatchType.EXHIBITION.value,
            title_vi="Bộ cốc men lam",
            title_en="Cobalt Ceramic Mug Set",
            quantity=500,
            completed_quantity=500,
            status=BatchStatus.COMPLETED.value,
            completed_at=date(2024, 10, 12),
            hero_media_id=hero_media.id,
        )
        locked_batch = ProductionBatch(
            batch_code="BT-LOCKED",
            workshop_id=locked_ws.id,
            batch_type=BatchType.EXHIBITION.value,
            title_vi="Lô xưởng bị khoá",
            quantity=20,
            completed_quantity=5,
            status=BatchStatus.PREPARING.value,
        )
        unverified_batch = ProductionBatch(
            batch_code="BT-UNVERIFIED",
            workshop_id=unverified_ws.id,
            batch_type=BatchType.EXHIBITION.value,
            title_vi="Lô xưởng chưa xác minh",
            quantity=15,
            completed_quantity=0,
            status=BatchStatus.PREPARING.value,
        )
        db.add_all([batch, locked_batch, unverified_batch])
        db.flush()

        db.add_all(
            [
                BatchProduct(batch_id=batch.id, product_id=p1.id),
                BatchProduct(batch_id=batch.id, product_id=p2.id),
                BatchProduct(batch_id=batch.id, product_id=p_draft.id),
            ]
        )

        # Insert milestones out of order (including tie-breaker on same sort_order=1 by date ASC)
        db.add_all(
            [
                BatchMilestone(
                    batch_id=batch.id,
                    milestone_date=date(2024, 10, 12),
                    title_vi="Nung và kiểm tra",
                    title_en=None,  # tests VI fallback when EN missing
                    description_vi="Sản phẩm được nung ở nhiệt độ cao 1280 độ C.",
                    description_en=None,
                    media_asset_id=None,
                    sort_order=2,
                ),
                BatchMilestone(
                    batch_id=batch.id,
                    milestone_date=date(2024, 10, 8),
                    title_vi="Vẽ men lam",
                    title_en="Cobalt Brushwork",
                    description_vi="Hoạ tiết men lam vẽ thủ công lấy cảm hứng từ hoa sen.",
                    description_en="Hand-painted cobalt lotus motifs inspired by nature.",
                    media_asset_id=ms2_media.id,
                    sort_order=1,
                ),
                BatchMilestone(
                    batch_id=batch.id,
                    milestone_date=date(2024, 10, 4),
                    title_vi="Tạo dáng thủ công",
                    title_en="Hand Wheel Throwing",
                    description_vi="Vuốt tay từng chiếc cốc trên bàn xoay thủ công.",
                    description_en="Wheel-throwing each mug by hand.",
                    media_asset_id=None,
                    sort_order=1,
                ),
                BatchMilestone(
                    batch_id=batch.id,
                    milestone_date=date(2024, 10, 2),
                    title_vi="Chọn và nhào đất",
                    title_en="Clay Selection & Kneading",
                    description_vi="Đất sét tuyển chọn từ vùng Bát Tràng, nhào kỹ đạt độ dẻo mịn.",
                    description_en="Selected Bat Trang clay kneaded to fine plasticity.",
                    media_asset_id=ms1_media.id,
                    sort_order=0,
                ),
            ]
        )
        db.commit()

        return SeededTraceFixture(
            batch_code=batch.batch_code,
            locked_batch_code=locked_batch.batch_code,
            unverified_batch_code=unverified_batch.batch_code,
            workshop_slug=ws.slug,
            published_product_slugs=(p1.slug, p2.slug),
            draft_product_slug=p_draft.slug,
            private_phone=private_phone,
            private_email=private_email,
        )


def test_lookup_api_normalizes_codes_and_only_returns_public_metadata(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    seeded = _seed_trace_fixture(clean_auth_db)
    with make_client() as guest:
        path = "/api/batches/lookup"
        guest.cookies.set("vcraft_lang", "en")
        response = guest.get(path, params={"code": " bt-026 "})
        assert response.status_code == 200
        assert response.json()["data"] == {
            "exists": True,
            "batch_code": "BT-026",
            "trace_url": "/lo-gom/BT-026",
            "title": "Cobalt Ceramic Mug Set",
        }
        locked = guest.get(path, params={"code": seeded.locked_batch_code}).json()["data"]
        assert locked["exists"] and locked["title"] == "Lô xưởng bị khoá"
        for code in (
            "",
            "BT-UNKNOWN",
            seeded.unverified_batch_code,
            "/lo-gom/BT-026",
            "BT_026",
        ):
            assert guest.get(path, params={"code": code}).json()["data"] == {"exists": False}


def test_lookup_form_redirects_only_to_matching_local_batches(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    seeded = _seed_trace_fixture(clean_auth_db)
    with make_client() as guest:
        for lang, title in (("vi", "Tra cứu nguồn gốc"), ("en", "Batch lookup")):
            guest.cookies.set("vcraft_lang", lang)
            page = guest.get("/truy-xuat")
            assert page.status_code == 200 and "cookie" in page.headers["vary"].lower()
            assert f"<title>{title} | vCraft Bát Tràng</title>" in page.text
            assert 'action="/truy-xuat"' in page.text and 'name="code"' in page.text
            assert 'href="/truy-xuat"' in page.text
            for bad in (
                "KHONG-TON-TAI",
                "https://evil.com",
                "//evil.com",
                seeded.unverified_batch_code,
            ):
                error = guest.get("/truy-xuat", params={"code": bad}, follow_redirects=False)
                assert error.status_code == 200 and "alert-error" in error.text
                assert f'value="{bad}"' in error.text and "location" not in error.headers
        for code in (" bt-026 ", "bt-locked"):
            result = guest.get("/truy-xuat", params={"code": code}, follow_redirects=False)
            assert result.status_code == 303
            assert result.headers["location"] == f"/lo-gom/{code.strip().upper()}"


def test_lookup_offers_a_camera_with_manual_fallback(
    make_client: ClientFactory,
) -> None:
    with make_client() as guest:
        for lang, button in (
            ("vi", "Mở camera quét mã QR"),
            ("en", "Scan QR code with camera"),
        ):
            guest.cookies.set("vcraft_lang", lang)
            html = guest.get("/truy-xuat").text.replace("\xa0", " ")
            assert button in html and "playsinline" in html
            assert "/static/js/qr_scanner.js" in html
            assert 'autocapitalize="characters"' in html and 'spellcheck="false"' in html


def test_lookup_features_the_latest_completed_public_batches(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    _seed_trace_fixture(clean_auth_db)
    with _db_session(clean_auth_db) as db:
        for batch in db.scalars(select(ProductionBatch)):
            batch.status = BatchStatus.COMPLETED
            batch.completed_at = date(2026, 10, 1)
        ws = db.scalar(select(Workshop).where(Workshop.slug == "xuong-an-gom"))
        assert ws
        for year in (2020, 2021, 2022, 2023):
            db.add(
                ProductionBatch(
                    batch_code=f"BT-{year}",
                    workshop_id=ws.id,
                    title_vi=f"Lô {year}",
                    quantity=1,
                    completed_quantity=1,
                    status=BatchStatus.COMPLETED,
                    completed_at=date(year, 1, 1),
                )
            )
        db.add(
            ProductionBatch(
                batch_code="BT-PENDING",
                workshop_id=ws.id,
                title_vi="Chưa nung",
                quantity=1,
            )
        )
        db.commit()
    with make_client() as guest:
        guest.cookies.set("vcraft_lang", "en")
        html = guest.get("/truy-xuat").text
        assert "Cobalt Ceramic Mug Set" in html and "An Gom Ceramic Studio" in html
        assert "bt026_hero_medium.webp" in html
        links = [
            html.index(f'href="/lo-gom/BT-{suffix}"') for suffix in ("026", "2023", "2022", "2021")
        ]
        assert links == sorted(links)
        for code in ("BT-LOCKED", "BT-UNVERIFIED", "BT-PENDING", "BT-2020"):
            assert code not in html


def test_origin_badge_requires_completion_and_a_milestone(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    seeded = _seed_trace_fixture(clean_auth_db)
    with make_client() as guest:
        path = f"/lo-gom/{seeded.batch_code}"
        html = guest.get(path).text.replace("\xa0", " ")
        assert "Chứng thực nguồn gốc" in html
        with _db_session(clean_auth_db) as db:
            batch = db.scalar(select(ProductionBatch).where(ProductionBatch.batch_code == "BT-026"))
            assert batch
            batch.status = BatchStatus.FIRING
            db.commit()
        html = guest.get(path).text.replace("\xa0", " ")
        assert "Chứng thực nguồn gốc" not in html
        assert "Đang sản xuất — nhật ký còn được cập nhật" in html


def test_public_batch_service_preserves_printed_codes_and_hides_drafts(
    clean_auth_db: str,
) -> None:
    seeded = _seed_trace_fixture(clean_auth_db)

    with _db_session(clean_auth_db) as db:
        service = PublicBatchService(
            batch_repository=BatchRepository(db),
            media_repository=MediaRepository(db),
        )

        locked = service.get_batch_by_code(seeded.locked_batch_code, lang="vi")
        assert locked is not None and not locked.products
        assert service.get_batch_by_code(seeded.unverified_batch_code, lang="vi") is None
        assert service.get_batch_by_code("BT-UNKNOWN", lang="vi") is None
        assert service.get_batch_by_code("../evil", lang="vi") is None

        vi_detail = service.get_batch_by_code(seeded.batch_code, lang="vi")
        assert vi_detail is not None
        assert vi_detail.batch_code == "BT-026"
        assert vi_detail.title == "Bộ cốc men lam"
        assert vi_detail.quantity == 500
        assert vi_detail.completed_quantity == 500
        assert vi_detail.status == "completed"
        assert vi_detail.completed_at_display == "12/10/2024"
        assert vi_detail.qr_url == "/api/batches/BT-026/qr"
        assert vi_detail.hero_photo is not None
        assert vi_detail.hero_photo.large_url.endswith("bt026_hero_large.webp")

        # Verified workshop metadata without private contact leakage
        assert vi_detail.workshop.slug == seeded.workshop_slug
        assert vi_detail.workshop.name == "Xưởng An Gốm"
        assert vi_detail.workshop.tagline == "Gìn giữ đất, thổi hồn gốm Việt"
        assert not hasattr(vi_detail.workshop, "phone")
        assert not hasattr(vi_detail.workshop, "email")

        # Milestones ordered strictly by (sort_order ASC, milestone_date ASC)
        assert [m.step_number for m in vi_detail.milestones] == [1, 2, 3, 4]
        assert [m.title for m in vi_detail.milestones] == [
            "Chọn và nhào đất",
            "Tạo dáng thủ công",
            "Vẽ men lam",
            "Nung và kiểm tra",
        ]
        assert vi_detail.milestones[0].short_date_display == "02.10"
        assert vi_detail.milestones[0].photo is not None
        assert vi_detail.milestones[3].photo is None

        # Only published products included (draft product excluded)
        assert {p.slug for p in vi_detail.products} == set(seeded.published_product_slugs)
        assert seeded.draft_product_slug not in {p.slug for p in vi_detail.products}

        # EN locale with VI fallback for milestone 4
        en_detail = service.get_batch_by_code(seeded.batch_code, lang="en")
        assert en_detail is not None
        assert en_detail.title == "Cobalt Ceramic Mug Set"
        assert en_detail.completed_at_display == "Oct 12, 2024"
        assert en_detail.workshop.name == "An Gom Ceramic Studio"
        assert (
            en_detail.workshop.tagline == "Preserving clay, breathing life into Vietnamese ceramics"
        )
        assert en_detail.milestones[0].title == "Clay Selection & Kneading"
        assert en_detail.milestones[0].short_date_display == "Oct 2"
        assert en_detail.milestones[1].title == "Hand Wheel Throwing"
        assert en_detail.milestones[3].title == "Nung và kiểm tra"


def test_public_traceability_page_renders_mockup_sections_bilingual_lightbox_and_404(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_trace_fixture(clean_auth_db)

    with make_client() as guest:
        vi_resp = guest.get(f"/lo-gom/{seeded.batch_code}")
        assert vi_resp.status_code == 200
        assert "cookie" in (vi_resp.headers.get("vary") or "").lower()
        vi_html = vi_resp.text
        vi_plain = vi_html.replace("\u00a0", " ")

        assert "Bộ cốc men lam | vCraft Bát Tràng" in vi_plain
        assert "data-batch-trace-root" in vi_html
        assert 'data-batch-code="BT-026"' in vi_html
        assert "Hành trình của một lô gốm" in vi_plain
        assert "lõ gốm" not in vi_plain.lower()
        assert 'aria-label="Trang chủ"' in vi_html
        assert 'href="/kham-pha"' in vi_html
        assert f'href="/xuong/{seeded.workshop_slug}"' in vi_html
        assert 'src="/api/batches/BT-026/qr"' in vi_html
        assert "Xưởng An Gốm" in vi_plain
        assert "Gìn giữ đất, thổi hồn gốm Việt" in vi_plain
        assert "Nhật ký do xưởng cập nhật" in vi_plain
        assert "500" in vi_plain
        assert "12/10/2024" in vi_plain

        # Ordered milestones with WebP srcset + workshop_gallery.js lightbox hooks
        pos_1 = vi_plain.index("Chọn và nhào đất")
        pos_2 = vi_plain.index("Vẽ men lam")
        pos_3 = vi_plain.index("Nung và kiểm tra")
        assert pos_1 < pos_2 < pos_3
        assert "bt026_hero_large.webp" in vi_html
        assert "bt026_ms1_medium.webp" in vi_html
        assert "data-lightbox-trigger" in vi_html
        assert "data-gallery-lightbox" in vi_html
        assert "/static/js/workshop_gallery.js" in vi_html

        # Published linked products shown; draft product & private contact hidden
        assert f'href="/san-pham/{seeded.published_product_slugs[0]}"' in vi_html
        assert f'href="/san-pham/{seeded.published_product_slugs[1]}"' in vi_html
        assert seeded.draft_product_slug not in vi_html
        assert seeded.private_phone not in vi_html
        assert seeded.private_email not in vi_html

        # EN locale renders translated copy + VI fallback for milestone 3
        guest.cookies.set("vcraft_lang", "en")
        en_resp = guest.get(f"/lo-gom/{seeded.batch_code}")
        assert en_resp.status_code == 200
        en_plain = en_resp.text.replace("\u00a0", " ")
        assert "Cobalt Ceramic Mug Set | vCraft Bát Tràng" in en_plain
        assert "Journey of a Ceramic Batch" in en_plain
        assert "An Gom Ceramic Studio" in en_plain
        assert "Oct 12, 2024" in en_plain
        assert "Hand-Painted Cobalt Lotus Mug Set" in en_plain
        en_pos_1 = en_plain.index("Clay Selection &amp; Kneading")
        en_pos_2 = en_plain.index("Cobalt Brushwork")
        en_pos_3 = en_plain.index("Nung và kiểm tra")
        assert en_pos_1 < en_pos_2 < en_pos_3

        locked = guest.get(f"/lo-gom/{seeded.locked_batch_code}")
        assert locked.status_code == 200 and "Lô xưởng bị khoá" in locked.text
        assert "/xuong/xuong-bi-khoa" not in locked.text

        # Unknown, unverified workshop, and unsafe batch_codes return HTML 404
        for bad_code in (
            "BT-UNKNOWN",
            seeded.unverified_batch_code,
            "BT-BAD.CODE",
        ):
            not_found = guest.get(f"/lo-gom/{bad_code}")
            assert not_found.status_code == 404
            assert "text/html" in (not_found.headers.get("content-type") or "")
