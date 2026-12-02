"""Integration tests for /san-pham/{slug} detail page & workshop products grid (Issue #20)."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.auth import User, UserRole
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category, GlazeType, Product, ProductMedia
from app.models.workshop import Workshop
from tests.conftest import ClientFactory


@dataclass(frozen=True)
class SeededDetailCatalog:
    """Slugs for seeded public and non-public products/workshops used in Issue #20 tests."""

    ws_a_slug: str
    ws_b_slug: str
    ws_empty_slug: str
    main_slug: str
    vi_only_slug: str
    draft_slug: str
    locked_slug: str
    unverified_slug: str


def _create_media(db: Session, *, owner_user_id: uuid.UUID, stem: str) -> MediaAsset:
    asset = MediaAsset(
        id=uuid.uuid4(),
        owner_user_id=owner_user_id,
        category=MediaCategory.PRODUCT.value,
        original_filename=f"{stem}.png",
        mime_type="image/webp",
        width=1200,
        height=900,
        size_bytes=42_000,
        thumb_path=f"product/{stem}_thumb.webp",
        medium_path=f"product/{stem}_medium.webp",
        large_path=f"product/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


def _seed_detail_catalog(database_url: str) -> SeededDetailCatalog:
    """Seed verified/hidden workshops and multi-photo/related/hidden products."""
    pw = Argon2PasswordHasher().hash("ValidPassword1")
    base_time = datetime(2026, 11, 20, 10, 0, 0, tzinfo=UTC)

    engine = create_engine(database_url)
    try:
        with Session(engine) as db:
            cats = {c.slug: c for c in db.scalars(select(Category)).all()}
            am_chen = cats["am-chen"]
            binh_hoa = cats["binh-hoa"]

            u_a = User(
                email="detail-a@battrang.vn",
                full_name="Nghệ nhân Nguyễn Văn Hùng",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            u_b = User(
                email="detail-b@battrang.vn",
                full_name="Nghệ nhân Trần Thị An",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            u_empty = User(
                email="detail-empty@battrang.vn",
                full_name="Nghệ nhân Lê Văn Minh",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            u_locked = User(
                email="detail-locked@battrang.vn",
                full_name="Nghệ nhân Khóa",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=False,
            )
            u_unverified = User(
                email="detail-unverified@battrang.vn",
                full_name="Nghệ nhân Chưa Duyệt",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add_all([u_a, u_b, u_empty, u_locked, u_unverified])
            db.flush()

            ws_a = Workshop(
                owner_user_id=u_a.id,
                slug="xuong-men-lam-hung",
                name_vi="Xưởng Gốm Men Lam Hùng",
                name_en="Hung Cobalt Ceramic Workshop",
                artisan_name="Nghệ nhân Nguyễn Văn Hùng",
                phone="0912 345 678",
                address_vi="Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
                address_en="Hamlet 3, Bát Tràng Commune, Hanoi",
                history_vi="Bốn đời giữ nghề men lam tại Xã Bát Tràng.",
                opening_hours="08:00 - 17:30",
                is_open_now=True,
                is_verified=True,
                is_active=True,
            )
            ws_b = Workshop(
                owner_user_id=u_b.id,
                slug="xuong-men-ngoc-an",
                name_vi="Xưởng Men Ngọc An",
                name_en=None,
                artisan_name="Nghệ nhân Trần Thị An",
                phone="0988 111 222",
                address_vi="Xóm 5, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Xưởng men ngọc thủ công.",
                opening_hours="08:30 - 17:00",
                is_verified=True,
                is_active=True,
            )
            ws_empty = Workshop(
                owner_user_id=u_empty.id,
                slug="xuong-chua-co-san-pham",
                name_vi="Xưởng Gốm Mới Minh",
                name_en="Minh New Workshop",
                artisan_name="Nghệ nhân Lê Văn Minh",
                phone="0977 333 444",
                address_vi="Xóm 1, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Xưởng mới thành lập.",
                opening_hours="09:00 - 17:00",
                is_verified=True,
                is_active=True,
            )
            ws_locked = Workshop(
                owner_user_id=u_locked.id,
                slug="xuong-khoa-detail",
                name_vi="Xưởng Bị Khóa Detail",
                artisan_name="Nghệ nhân Khóa",
                phone="0901 111 222",
                address_vi="Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Khóa.",
                opening_hours="08:00 - 17:00",
                is_verified=True,
                is_active=False,
            )
            ws_unverified = Workshop(
                owner_user_id=u_unverified.id,
                slug="xuong-chua-duyet-detail",
                name_vi="Xưởng Chưa Duyệt Detail",
                artisan_name="Nghệ nhân Chưa Duyệt",
                phone="0902 111 222",
                address_vi="Xóm 4, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Chưa duyệt.",
                opening_hours="08:00 - 17:00",
                is_verified=False,
                is_active=True,
            )
            db.add_all([ws_a, ws_b, ws_empty, ws_locked, ws_unverified])
            db.flush()

            # Main product with 3 gallery photos
            m1 = _create_media(db, owner_user_id=u_a.id, stem="am_sen_1")
            m2 = _create_media(db, owner_user_id=u_a.id, stem="am_sen_2")
            m3 = _create_media(db, owner_user_id=u_a.id, stem="am_sen_3")
            m_rel = _create_media(db, owner_user_id=u_a.id, stem="binh_rel")

            p_main = Product(
                workshop_id=ws_a.id,
                category_id=am_chen.id,
                slug="am-tra-men-lam-ve-sen-doc-ban",
                name_vi="Ấm trà men lam vẽ sen độc bản",
                name_en="One-of-a-Kind Cobalt Lotus Tea Set",
                description_vi=(
                    "Ấm trà vuốt tay trên bàn xoay cổ, vẽ hoa sen bằng bút lông tự nhiên."
                ),
                description_en="Wheel-thrown teapot with hand-painted lotus brushwork.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=1_450_000,
                dimensions="Cao 14cm, dung tích 450ml",
                cover_media_id=m1.id,
                is_published=True,
                created_at=base_time + timedelta(hours=1),
            )
            db.add(p_main)
            db.flush()
            db.add_all(
                [
                    ProductMedia(product_id=p_main.id, media_asset_id=m1.id, sort_order=0),
                    ProductMedia(product_id=p_main.id, media_asset_id=m2.id, sort_order=1),
                    ProductMedia(product_id=p_main.id, media_asset_id=m3.id, sort_order=2),
                ]
            )

            # 3 additional published products in Workshop A (same workshop)
            for idx in range(1, 4):
                rel = Product(
                    workshop_id=ws_a.id,
                    category_id=binh_hoa.id,
                    slug=f"binh-men-lam-lien-quan-{idx}",
                    name_vi=f"Bình men lam liên quan {idx}",
                    name_en=f"Related Cobalt Vase {idx}",
                    description_vi=f"Mô tả bình liên quan {idx}.",
                    glaze_type=GlazeType.MEN_LAM.value,
                    price_vnd=700_000 + idx * 100_000,
                    cover_media_id=m_rel.id,
                    is_published=True,
                    created_at=base_time + timedelta(minutes=10 + idx),
                )
                db.add(rel)

            # 2 published products in Workshop B (same category am-chen, #1 is VI-only for fallback)
            p_vi_only = Product(
                workshop_id=ws_b.id,
                category_id=am_chen.id,
                slug="bo-am-men-ngoc-vi-only",
                name_vi="Bộ ấm men ngọc cổ truyền",
                name_en=None,
                description_vi="Men ngọc thủ công nung ở 1280 độ C.",
                description_en=None,
                glaze_type=GlazeType.MEN_NGOC.value,
                price_vnd=2_100_000,
                dimensions="Cao 12cm",
                is_published=True,
                created_at=base_time + timedelta(minutes=20),
            )
            p_b2 = Product(
                workshop_id=ws_b.id,
                category_id=am_chen.id,
                slug="chen-tra-men-ngoc-phu",
                name_vi="Chén trà men ngọc phụ",
                name_en="Celadon Companion Teacup",
                description_vi="Chén trà men ngọc.",
                glaze_type=GlazeType.MEN_NGOC.value,
                price_vnd=320_000,
                is_published=True,
                created_at=base_time + timedelta(minutes=21),
            )
            # Non-public products that must 404 and never leak into related or workshop grid
            p_draft = Product(
                workshop_id=ws_a.id,
                category_id=am_chen.id,
                slug="am-tra-nhap-detail-an",
                name_vi="Ấm trà Nháp Đang Ẩn",
                description_vi="Bản nháp không công khai.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=900_000,
                is_published=False,
                created_at=base_time + timedelta(hours=3),
            )
            p_locked = Product(
                workshop_id=ws_locked.id,
                category_id=am_chen.id,
                slug="am-tra-xuong-khoa-detail",
                name_vi="Ấm trà Xưởng Bị Khóa",
                description_vi="Thuộc xưởng khóa.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=800_000,
                is_published=True,
                created_at=base_time + timedelta(hours=4),
            )
            p_unverified = Product(
                workshop_id=ws_unverified.id,
                category_id=am_chen.id,
                slug="am-tra-xuong-chua-duyet-detail",
                name_vi="Ấm trà Xưởng Chưa Duyệt",
                description_vi="Thuộc xưởng chưa duyệt.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=750_000,
                is_published=True,
                created_at=base_time + timedelta(hours=5),
            )
            db.add_all([p_vi_only, p_b2, p_draft, p_locked, p_unverified])
            db.commit()
    finally:
        engine.dispose()

    return SeededDetailCatalog(
        ws_a_slug="xuong-men-lam-hung",
        ws_b_slug="xuong-men-ngoc-an",
        ws_empty_slug="xuong-chua-co-san-pham",
        main_slug="am-tra-men-lam-ve-sen-doc-ban",
        vi_only_slug="bo-am-men-ngoc-vi-only",
        draft_slug="am-tra-nhap-detail-an",
        locked_slug="am-tra-xuong-khoa-detail",
        unverified_slug="am-tra-xuong-chua-duyet-detail",
    )


def test_product_detail_page_renders_gallery_rfq_cta_related_and_blocks_hidden(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_detail_catalog(clean_auth_db)

    with make_client() as client:
        # Public VI product detail
        vi_resp = client.get(f"/san-pham/{seeded.main_slug}")
        assert vi_resp.status_code == 200
        assert vi_resp.headers["content-type"].startswith("text/html")
        vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
        assert "cookie" in vary_values

        html = vi_resp.text
        plain = html.replace("\u00a0", " ")
        assert "<title>Ấm trà men lam vẽ sen độc bản | vCraft Bát Tràng</title>" in plain
        assert "Ấm trà men lam vẽ sen độc bản" in plain
        assert "Ấm trà vuốt tay trên bàn xoay cổ" in plain
        assert "1.450.000 đ" in plain
        assert "Ấm chén" in plain
        assert "Men lam" in plain
        assert "Cao 14cm, dung tích 450ml" in plain

        # Responsive WebP gallery + 3 thumbnails + lightbox + product_gallery.js
        assert "/media/product/am_sen_1_large.webp" in html
        assert "/media/product/am_sen_2_thumb.webp" in html
        assert "/media/product/am_sen_3_thumb.webp" in html
        assert html.count("data-gallery-thumb") == 3
        assert 'aria-current="true"' in html
        assert "data-product-lightbox" in html
        assert "/static/js/product_gallery.js" in html

        # Verified workshop card & RFQ CTA with prefilled product/workshop/category
        assert 'href="/kham-pha"' in html
        assert 'aria-current="page"' in html
        assert "Xưởng Gốm Men Lam Hùng" in plain
        assert "Xóm 3, Xã Bát Tràng, Thành phố Hà Nội" in plain
        assert "08:00 - 17:30" in plain
        assert "Xem xưởng" in plain
        assert f'href="/xuong/{seeded.ws_a_slug}"' in html
        expected_rfq = (
            f"/yeu-cau-bao-gia/tao?product={seeded.main_slug}"
            f"&amp;workshop={seeded.ws_a_slug}&amp;category=am-chen"
        )
        assert "Yêu cầu báo giá sản phẩm này" in plain
        assert f'href="{expected_rfq}"' in html

        # Related products capped at 4 and exclude current product & all hidden items
        assert html.count("data-related-product-card") == 4
        related_section = html.split("data-related-products", 1)[1]
        assert seeded.main_slug not in related_section
        for hidden_text in (
            "Ấm trà Nháp Đang Ẩn",
            "Ấm trà Xưởng Bị Khóa",
            "Ấm trà Xưởng Chưa Duyệt",
            seeded.draft_slug,
            seeded.locked_slug,
            seeded.unverified_slug,
        ):
            assert hidden_text not in plain

        # Bilingual EN localization + VI fallback on VI-only product
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get(f"/san-pham/{seeded.main_slug}")
        assert en_resp.status_code == 200
        en_plain = en_resp.text.replace("\u00a0", " ")
        assert "<title>One-of-a-Kind Cobalt Lotus Tea Set | vCraft Bát Tràng</title>" in en_plain
        assert "Wheel-thrown teapot with hand-painted lotus brushwork." in en_plain
        assert "1,450,000 VND" in en_plain
        assert "Tea Sets" in en_plain
        assert "Cobalt glaze" in en_plain
        assert "Hung Cobalt Ceramic Workshop" in en_plain
        assert "Hamlet 3, Bát Tràng Commune, Hanoi" in en_plain

        fb_resp = client.get(f"/san-pham/{seeded.vi_only_slug}")
        assert fb_resp.status_code == 200
        fb_plain = fb_resp.text.replace("\u00a0", " ")
        assert "Bộ ấm men ngọc cổ truyền" in fb_plain
        assert "2,100,000 VND" in fb_plain
        assert "Xưởng Men Ngọc An" in fb_plain
        # 0-photo product omits lightbox & renders clean ceramic placeholder
        assert "data-product-lightbox" not in fb_resp.text
        assert "Bát Tràng Ceramic" in fb_plain

        # Draft, locked-workshop, unverified-workshop, and unknown slugs return bilingual 404
        for missing_slug in (
            seeded.draft_slug,
            seeded.locked_slug,
            seeded.unverified_slug,
            "khong-ton-tai-san-pham",
        ):
            resp_404 = client.get(f"/san-pham/{missing_slug}")
            assert resp_404.status_code == 404
            assert "404" in resp_404.text
            assert "/kham-pha" in resp_404.text


def test_workshop_detail_page_renders_published_products_grid_and_hides_drafts(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_detail_catalog(clean_auth_db)

    with make_client() as client:
        # Workshop A has 4 published products and 1 draft product
        vi_resp = client.get(f"/xuong/{seeded.ws_a_slug}")
        assert vi_resp.status_code == 200
        html = vi_resp.text
        plain = html.replace("\u00a0", " ")
        products_section = html.split('id="workshop-products-section"', 1)[1].split(
            "</section>", 1
        )[0]
        products_plain = products_section.replace("\u00a0", " ")

        assert products_section.count("data-workshop-product-card") == 4
        assert f'href="/san-pham/{seeded.main_slug}"' in products_section
        assert "Ấm trà men lam vẽ sen độc bản" in products_plain
        assert "1.450.000 đ" in products_plain
        assert "/media/product/am_sen_1_thumb.webp" in products_section
        assert f'href="/kham-pha?workshop={seeded.ws_a_slug}"' in products_section

        # Drafts and other workshops' products MUST NOT appear
        assert seeded.draft_slug not in plain
        assert "Ấm trà Nháp Đang Ẩn" not in plain
        assert seeded.vi_only_slug not in products_section

        # EN locale localizes workshop's product grid
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get(f"/xuong/{seeded.ws_a_slug}")
        assert en_resp.status_code == 200
        en_section = (
            en_resp.text.split('id="workshop-products-section"', 1)[1]
            .split("</section>", 1)[0]
            .replace("\u00a0", " ")
        )
        assert "One-of-a-Kind Cobalt Lotus Tea Set" in en_section
        assert "1,450,000 VND" in en_section
        assert "Tea Sets" in en_section

        # Workshop with 0 published products renders clean empty state
        empty_resp = client.get(f"/xuong/{seeded.ws_empty_slug}")
        assert empty_resp.status_code == 200
        assert "data-workshop-product-card" not in empty_resp.text
