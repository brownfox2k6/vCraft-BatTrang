"""Integration tests for the public Bát Tràng exhibition homepage `/` (Issue #21)."""

import html as html_lib
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.auth import User, UserRole
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category, GlazeType, Product, ProductMedia
from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind
from tests.conftest import ClientFactory

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HERO_IMG_DIR = PROJECT_ROOT / "app" / "static" / "img"
CRAFT_IMG_DIR = HERO_IMG_DIR / "craft"
HERO_WEBP_FILENAMES = (
    "hero-battrang.webp",
    "hero-glazing.webp",
    "hero-kiln.webp",
    "hero-gallery.webp",
)
CRAFT_WEBP_FILENAMES = (
    "01-clay-prep.webp",
    "02-wheel-shaping.webp",
    "03-hand-painting.webp",
    "04-traditional-glazing.webp",
    "05-kiln-firing-qr.webp",
)
HERITAGE_GLAZE_CODES = (
    GlazeType.MEN_LAM.value,
    GlazeType.MEN_RAN.value,
    GlazeType.MEN_NGOC.value,
    GlazeType.MEN_NAU.value,
    GlazeType.GOM_MOC.value,
)


@contextmanager
def _db_session(db_url: str) -> Iterator[Session]:
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


def _create_asset(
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
        size_bytes=48_000,
        thumb_path=f"{category.value}/{stem}_thumb.webp",
        medium_path=f"{category.value}/{stem}_medium.webp",
        large_path=f"{category.value}/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


def test_homepage_renders_real_webp_hero_and_graceful_empty_fallback(
    make_client: ClientFactory,
) -> None:
    for filename in HERO_WEBP_FILENAMES:
        img_path = HERO_IMG_DIR / filename
        assert img_path.is_file(), f"Expected real hero WebP at {img_path}"
        with Image.open(img_path) as hero_img:
            assert hero_img.format == "WEBP"
            assert hero_img.width >= 800
            assert hero_img.height >= 500

    with make_client() as anon:
        vi_resp = anon.get("/")
        assert vi_resp.status_code == 200
        vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
        assert "cookie" in vary_values
        html_vi = vi_resp.text
        for filename in HERO_WEBP_FILENAMES:
            assert f"/static/img/{filename}" in html_vi

        hero_section_vi = html_vi.split("data-hero-slideshow", 1)[1].split("</section>", 1)[0]
        assert "Tinh hoa" not in hero_section_vi
        assert "TINH HOA" not in hero_section_vi
        assert "data-hero-counter" not in hero_section_vi
        assert "01 / 04" not in hero_section_vi

        assert "Mỗi nếp nhà, một câu\u00a0chuyện" in html_vi
        assert "Tác\u00a0phẩm nổi bật" in html_vi
        assert "Xã\u00a0Bát\u00a0Tràng" in html_vi
        assert "Gia Lâm" not in html_vi
        assert "Thôn Bát Tràng" not in html_vi
        assert 'id="quy-trinh"' in html_vi
        assert "data-craft-process" in html_vi
        assert "/static/js/home_exhibition.js" in html_vi
        for path in (
            "/kham-pha",
            "/kham-pha?category=binh-hoa",
            "/kham-pha?category=am-chen",
            "/ban-do",
            "/xuong",
            "/yeu-cau-bao-gia/tao",
            "/lo-gom/BT-026",
        ):
            assert f'href="{path}"' in html_vi
        # Always-visible craft pillars & 5-step craft process + empty-DB fallback copy
        assert "Truy xuất lô\u00a0gốm\u00a0QR" in html_vi
        assert "Bình hoa" in html_vi
        assert "Danh bạ xưởng\u00a0gốm Bát\u00a0Tràng đang được cập\u00a0nhật" in html_vi
        assert "Bộ sưu tập tác\u00a0phẩm đang được trưng bày\xa0dần" in html_vi

        craft_section_vi = _extract_section(html_vi, "quy-trinh")
        craft_plain_vi = _normalize_ws(craft_section_vi)
        assert "5 bước Đất hóa Tinh hoa" in craft_plain_vi
        assert "01/05" in craft_plain_vi
        assert "Gia Lâm" not in craft_plain_vi
        assert "Thôn Bát Tràng" not in craft_plain_vi
        for filename in CRAFT_WEBP_FILENAMES:
            assert f"/static/img/craft/{filename}" in craft_section_vi
        for step_idx in range(5):
            step_match = re.search(
                rf"<button\b[^>]*data-craft-step=\"{step_idx}\"[^>]*>",
                craft_section_vi,
            )
            assert step_match is not None, f"Missing craft step button {step_idx}"
            if step_idx == 0:
                assert 'aria-current="step"' in step_match.group(0)
            else:
                assert "aria-current" not in step_match.group(0)

        anon.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = anon.get("/")
        assert en_resp.status_code == 200
        html_en = en_resp.text
        for filename in HERO_WEBP_FILENAMES:
            assert f"/static/img/{filename}" in html_en
        hero_section_en = html_en.split("data-hero-slideshow", 1)[1].split("</section>", 1)[0]
        assert "Craft Village Heritage" not in hero_section_en

        assert "Every Workshop, a\u00a0Story" in html_en
        assert "Featured Ceramics" in html_en
        assert "Bát\u00a0Tràng\u00a0Commune" in html_en
        assert "Meet the\u00a0Artisans" in html_en
        assert "Tea Sets" in html_en
        assert "Vases" in html_en
        craft_section_en = _extract_section(html_en, "quy-trinh")
        craft_plain_en = _normalize_ws(craft_section_en)
        assert "5 Steps from Clay to Masterpiece" in craft_plain_en
        assert "01/05" in craft_plain_en
        assert "Select & refine white clay" in craft_plain_en
        assert "Kiln firing at 1,250°C & QR traceability" in craft_plain_en
        assert 'href="/lo-gom/BT-026"' in craft_section_en
        assert "Verified\u00a0workshop directory is being\u00a0curated" in html_en
        assert "Featured ceramic works are arriving\u00a0soon" in html_en


def test_homepage_displays_verified_workshops_and_featured_products_without_leaking_hidden(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    hasher = Argon2PasswordHasher()
    pw_hash = hasher.hash("ValidPassword1")
    base_ts = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    with _db_session(clean_auth_db) as db:
        cat_binh = db.scalar(select(Category).where(Category.slug == "binh-hoa"))
        assert cat_binh is not None

        def _make_workshop(
            *,
            idx: int,
            slug: str,
            name_vi: str,
            name_en: str,
            is_verified: bool = True,
            is_active: bool = True,
            is_open_now: bool = True,
            with_cover: bool = True,
        ) -> tuple[Workshop, User]:
            owner = User(
                email=f"home.ws{idx}@battrang.vn",
                full_name=f"Nghệ nhân {idx}",
                password_hash=pw_hash,
                role=UserRole.ARTISAN.value,
                is_active=is_active,
            )
            db.add(owner)
            db.flush()

            cover = (
                _create_asset(
                    db,
                    owner_user_id=owner.id,
                    category=MediaCategory.WORKSHOP,
                    stem=f"home_ws_{slug}",
                )
                if with_cover
                else None
            )
            ws = Workshop(
                owner_user_id=owner.id,
                slug=slug,
                name_vi=name_vi,
                name_en=name_en,
                tagline_vi=f"Khẩu hiệu {name_vi}",
                tagline_en=f"Tagline {name_en}",
                artisan_name=f"Nghệ nhân {idx}",
                phone=f"091200000{idx}",
                address_vi=f"Xóm {idx}, Xã Bát Tràng, Thành phố Hà Nội",
                address_en=f"Hamlet {idx}, Bát Tràng Commune, Hanoi",
                history_vi="Truyền thống làm gốm thủ công nhiều đời tại Xã Bát Tràng.",
                history_en="Multi-generational ceramic craft in Bát Tràng Commune.",
                opening_hours="08:00 - 17:30",
                is_open_now=is_open_now,
                has_experience=True,
                cover_media_id=cover.id if cover else None,
                is_verified=is_verified,
                is_active=is_active,
                created_at=base_ts + timedelta(hours=idx),
            )
            db.add(ws)
            db.flush()
            if cover is not None:
                db.add(
                    WorkshopMedia(
                        workshop_id=ws.id,
                        media_asset_id=cover.id,
                        kind=WorkshopMediaKind.GALLERY.value,
                        sort_order=0,
                    )
                )
            return ws, owner

        ws1, u1 = _make_workshop(
            idx=1,
            slug="xuong-an-gom-home",
            name_vi="Xưởng An Gốm",
            name_en="An Pottery Studio",
            with_cover=True,
        )
        ws2, u2 = _make_workshop(
            idx=2,
            slug="xuong-gom-moc-home",
            name_vi="Gốm Mộc Gia Truyền",
            name_en="Heritage Raw Clay",
            with_cover=True,
        )
        ws3, u3 = _make_workshop(
            idx=3,
            slug="xuong-nha-lam-home",
            name_vi="Nhà Gốm Lam",
            name_en="Lam Cobalt House",
            with_cover=True,
        )
        ws4, _ = _make_workshop(
            idx=4,
            slug="xuong-men-ran-home",
            name_vi="Xưởng Men Rạn Cổ",
            name_en="Heritage Crackle Studio",
            with_cover=True,
        )
        ws5, _ = _make_workshop(
            idx=5,
            slug="xuong-gom-nau-home",
            name_vi="Xưởng Gốm Nâu",
            name_en="Brown Clay Studio",
            with_cover=True,
        )
        ws6, _ = _make_workshop(
            idx=6,
            slug="xuong-men-ngoc-home",
            name_vi="Xưởng Men Ngọc",
            name_en="Celadon Glaze Studio",
            with_cover=True,
        )
        ws7_nocover, _ = _make_workshop(
            idx=7,
            slug="xuong-khong-anh-home",
            name_vi="Xưởng Chưa Có Ảnh",
            name_en="No Cover Workshop",
            with_cover=False,
        )
        ws_unverified, u_unv = _make_workshop(
            idx=8,
            slug="xuong-chua-duyet-home",
            name_vi="Xưởng Chưa Xác Minh",
            name_en="Unverified Workshop",
            is_verified=False,
            is_active=True,
        )
        ws_locked, u_lock = _make_workshop(
            idx=9,
            slug="xuong-bi-khoa-home",
            name_vi="Xưởng Đang Bị Khóa",
            name_en="Locked Workshop",
            is_verified=True,
            is_active=False,
        )

        def _make_product(
            *,
            idx: int,
            ws: Workshop,
            owner: User,
            slug: str,
            name_vi: str,
            name_en: str,
            price_vnd: int,
            is_featured: bool = False,
            is_published: bool = True,
        ) -> None:
            asset = _create_asset(
                db,
                owner_user_id=owner.id,
                category=MediaCategory.PRODUCT,
                stem=f"home_prod_{slug}",
            )
            product = Product(
                workshop_id=ws.id,
                category_id=cat_binh.id,
                slug=slug,
                name_vi=name_vi,
                name_en=name_en,
                description_vi="Tác phẩm gốm vẽ tay thủ công.",
                description_en="Handcrafted ceramic piece.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=price_vnd,
                cover_media_id=asset.id,
                is_published=is_published,
                is_featured=is_featured,
                created_at=base_ts + timedelta(hours=idx),
            )
            db.add(product)
            db.flush()
            db.add(
                ProductMedia(
                    product_id=product.id,
                    media_asset_id=asset.id,
                    sort_order=0,
                )
            )

        _make_product(
            idx=1,
            ws=ws1,
            owner=u1,
            slug="binh-sen-cu-nhat-ngoai-top-8",
            name_vi="Bình Sen Cũ Nhất Ngoài Top 8",
            name_en="Oldest Vase Excluded By Limit",
            price_vnd=1_000_000,
            is_featured=False,
        )
        for extra_idx, (ws_item, owner_item) in enumerate(
            ((ws1, u1), (ws2, u2), (ws3, u3), (ws1, u1), (ws2, u2), (ws3, u3)),
            start=2,
        ):
            _make_product(
                idx=extra_idx,
                ws=ws_item,
                owner=owner_item,
                slug=f"tac-pham-thuong-{extra_idx}",
                name_vi=f"Tác Phẩm Thủ Công {extra_idx}",
                name_en=f"Handcrafted Piece {extra_idx}",
                price_vnd=1_100_000 + extra_idx * 50_000,
                is_featured=False,
            )
        _make_product(
            idx=8,
            ws=ws2,
            owner=u2,
            slug="choe-rong-tieu-bieu",
            name_vi="Chóe Rồng Men Lam Tiêu Biểu",
            name_en="Featured Dragon Jar",
            price_vnd=4_500_000,
            is_featured=True,
        )
        _make_product(
            idx=9,
            ws=ws3,
            owner=u3,
            slug="am-tra-co-tieu-bieu",
            name_vi="Ấm Trà Cổ Tiêu Biểu",
            name_en="Featured Heritage Teapot",
            price_vnd=1_850_000,
            is_featured=True,
        )
        _make_product(
            idx=10,
            ws=ws1,
            owner=u1,
            slug="binh-ngoc-an-nhap",
            name_vi="Bình Men Ngọc Bản Nháp",
            name_en="Unpublished Jade Vase",
            price_vnd=900_000,
            is_featured=True,
            is_published=False,
        )
        _make_product(
            idx=11,
            ws=ws_locked,
            owner=u_lock,
            slug="binh-xuong-khoa",
            name_vi="Sản Phẩm Xưởng Bị Khóa",
            name_en="Locked Workshop Product",
            price_vnd=2_100_000,
            is_featured=True,
            is_published=True,
        )
        _make_product(
            idx=12,
            ws=ws_unverified,
            owner=u_unv,
            slug="binh-xuong-chua-duyet",
            name_vi="Sản Phẩm Xưởng Chưa Duyệt",
            name_en="Unverified Workshop Product",
            price_vnd=2_200_000,
            is_featured=True,
            is_published=True,
        )
        db.commit()

    with make_client() as anon:
        vi_resp = anon.get("/")
        assert vi_resp.status_code == 200
        html_vi = vi_resp.text

        # Verified active workshops with covers appear in carousel (capped at 6); 7th/hidden leak
        for expected_slug, expected_name in (
            ("xuong-an-gom-home", "Xưởng An Gốm"),
            ("xuong-gom-moc-home", "Gốm Mộc Gia Truyền"),
            ("xuong-nha-lam-home", "Nhà Gốm Lam"),
            ("xuong-men-ran-home", "Xưởng Men Rạn Cổ"),
            ("xuong-gom-nau-home", "Xưởng Gốm Nâu"),
            ("xuong-men-ngoc-home", "Xưởng Men Ngọc"),
        ):
            assert f'href="/xuong/{expected_slug}"' in html_vi
            assert expected_name in html_vi
            assert f"home_ws_{expected_slug}_medium.webp" in html_vi

        assert 'data-carousel-track="workshops"' in html_vi
        assert 'data-carousel-track="products"' in html_vi
        assert "Xưởng Chưa Có Ảnh" not in html_vi
        assert "Xưởng Chưa Xác Minh" not in html_vi
        assert "Xưởng Đang Bị Khóa" not in html_vi

        # Featured published products appear before non-featured, capped at 8; hidden never leak
        assert "Chóe Rồng Men Lam Tiêu Biểu" in html_vi
        assert "Ấm Trà Cổ Tiêu Biểu" in html_vi
        assert "Tác Phẩm Thủ Công 7" in html_vi
        assert "Bình Sen Cũ Nhất Ngoài Top 8" not in html_vi
        assert "4.500.000 đ" in html_vi
        assert "home_prod_choe-rong-tieu-bieu_medium.webp" in html_vi
        assert html_vi.index("Ấm Trà Cổ Tiêu Biểu") < html_vi.index("Tác Phẩm Thủ Công 7")
        assert html_vi.index("Chóe Rồng Men Lam Tiêu Biểu") < html_vi.index("Tác Phẩm Thủ Công 7")

        assert "Bình Men Ngọc Bản Nháp" not in html_vi
        assert "Sản Phẩm Xưởng Bị Khóa" not in html_vi
        assert "Sản Phẩm Xưởng Chưa Duyệt" not in html_vi

        # Switch to English and verify localized workshops, products, and VND currency
        anon.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = anon.get("/")
        assert en_resp.status_code == 200
        html_en = en_resp.text
        assert "An Pottery Studio" in html_en
        assert "Heritage Raw Clay" in html_en
        assert "Lam Cobalt House" in html_en
        assert "Featured Dragon Jar" in html_en
        assert "Featured Heritage Teapot" in html_en
        assert "4,500,000 VND" in html_en
        assert "Unpublished Jade Vase" not in html_en
        assert "Locked Workshop Product" not in html_en
        assert "Unverified Workshop Product" not in html_en

        # Category AJAX endpoint used by home_exhibition.js returns localized category items
        cat_api = anon.get("/api/products?category=binh-hoa&page_size=8")
        assert cat_api.status_code == 200
        cat_items = cat_api.json()["data"]
        assert len(cat_items) == 8
        assert all(item["category_slug"] == "binh-hoa" for item in cat_items)


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(text).replace("\u00a0", " ")).strip()


def _extract_section(html: str, section_id: str) -> str:
    return html.split(f'id="{section_id}"', 1)[1].split("</section>", 1)[0]


def test_homepage_glaze_showcase_and_craft_assets(make_client: ClientFactory) -> None:
    for filename in CRAFT_WEBP_FILENAMES:
        img_path = CRAFT_IMG_DIR / filename
        assert img_path.is_file(), f"Expected craft WebP at {img_path}"
        with Image.open(img_path) as craft_img:
            assert craft_img.format == "WEBP"
            assert craft_img.width >= 800
            assert craft_img.height >= 500

    with make_client() as anon:
        for filename in CRAFT_WEBP_FILENAMES:
            asset_resp = anon.get(f"/static/img/craft/{filename}")
            assert asset_resp.status_code == 200

        vi_resp = anon.get("/")
        assert vi_resp.status_code == 200
        vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
        assert "cookie" in vary_values
        html_vi = vi_resp.text

        assert 'id="ngu-men"' in html_vi
        assert "data-glaze-showcase" in html_vi
        assert 'role="radiogroup"' in html_vi
        glaze_section_vi = _extract_section(html_vi, "ngu-men")
        glaze_plain_vi = _normalize_ws(glaze_section_vi)

        assert "Ngũ Men Cổ Bát Tràng" in glaze_plain_vi
        for label in ("Men Lam", "Men Rạn", "Men Ngọc", "Men Nâu", "Gốm Mộc"):
            assert label in glaze_plain_vi
        assert "Gia Lâm" not in glaze_plain_vi
        assert "Thôn Bát Tràng" not in glaze_plain_vi

        for idx, code in enumerate(HERITAGE_GLAZE_CODES):
            tab_match = re.search(
                rf"<button\b[^>]*data-glaze-tab=\"{code}\"[^>]*>", glaze_section_vi
            )
            assert tab_match is not None, f"Missing glaze tab for {code}"
            tab_tag = tab_match.group(0)
            assert 'role="radio"' in tab_tag
            assert f'aria-checked="{"true" if idx == 0 else "false"}"' in tab_tag
            assert f'tabindex="{"0" if idx == 0 else "-1"}"' in tab_tag

            panel_match = re.search(
                rf"<div\b[^>]*data-glaze-panel=\"{code}\"[^>]*>",
                glaze_section_vi,
            )
            assert panel_match is not None, f"Missing glaze panel for {code}"
            panel_tag = panel_match.group(0)
            if idx == 0:
                assert "hidden" not in panel_tag
            else:
                assert re.search(r"\bhidden\b", panel_tag) is not None
            assert f'href="/kham-pha?glaze={code}"' in glaze_section_vi

        anon.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = anon.get("/")
        assert en_resp.status_code == 200
        glaze_section_en = _extract_section(en_resp.text, "ngu-men")
        glaze_plain_en = _normalize_ws(glaze_section_en)
        assert "Five Heritage Glazes" in glaze_plain_en
        for label in (
            "Cobalt Glaze",
            "Crackle Glaze",
            "Celadon Glaze",
            "Brown Glaze",
            "Raw Stoneware",
        ):
            assert label in glaze_plain_en
        for code in HERITAGE_GLAZE_CODES:
            assert f'href="/kham-pha?glaze={code}"' in glaze_section_en
