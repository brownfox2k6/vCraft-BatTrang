"""Integration tests for public explore catalog (/kham-pha) and GET /api/products (Issue #18)."""

import unicodedata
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
class SeededCatalog:
    """Slugs of seeded public and non-public ceramic products for explore tests."""

    ws_a_slug: str
    ws_b_slug: str
    p1_slug: str
    p2_slug: str
    p3_slug: str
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
        width=960,
        height=720,
        size_bytes=38_000,
        thumb_path=f"product/{stem}_thumb.webp",
        medium_path=f"product/{stem}_medium.webp",
        large_path=f"product/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


def _seed_explore_catalog(database_url: str) -> SeededCatalog:
    """Seed verified/hidden workshops and published/draft products for filtering and sorting."""
    hasher = Argon2PasswordHasher()
    pw = hasher.hash("ValidPassword1")
    base_time = datetime(2026, 11, 20, 10, 0, 0, tzinfo=UTC)

    engine = create_engine(database_url)
    try:
        with Session(engine) as db:
            cats = {c.slug: c for c in db.scalars(select(Category)).all()}
            am_chen = cats["am-chen"]
            binh_hoa = cats["binh-hoa"]

            # Workshops: A (full bilingual), B (VI-only fallback), C (locked), D (unverified)
            u_a = User(
                email="explore-a@battrang.vn",
                full_name="Nghệ nhân Nguyễn Văn Hùng",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            u_b = User(
                email="explore-b@battrang.vn",
                full_name="Nghệ nhân Trần Thị An",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            u_c = User(
                email="explore-locked@battrang.vn",
                full_name="Nghệ nhân Bị Khoá",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=False,
            )
            u_d = User(
                email="explore-unverified@battrang.vn",
                full_name="Nghệ nhân Chưa Duyệt",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add_all([u_a, u_b, u_c, u_d])
            db.flush()

            ws_a = Workshop(
                owner_user_id=u_a.id,
                slug="xuong-men-lam-co",
                name_vi="Xưởng Gốm Men Lam Cổ",
                name_en="Heritage Cobalt Workshop",
                artisan_name="Nghệ nhân Nguyễn Văn Hùng",
                phone="0912 345 678",
                address_vi="Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
                address_en="Hamlet 3, Bát Tràng Commune, Hanoi",
                history_vi="Gia đình giữ nghề men lam bốn đời tại Xã Bát Tràng.",
                opening_hours="08:00 - 17:30",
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
                history_vi="Xưởng chuyên men ngọc truyền thống tại Xã Bát Tràng.",
                opening_hours="08:30 - 17:00",
                is_verified=True,
                is_active=True,
            )
            ws_c = Workshop(
                owner_user_id=u_c.id,
                slug="xuong-khoa-sp",
                name_vi="Xưởng Đang Bị Khoá",
                artisan_name="Nghệ nhân Bị Khoá",
                phone="0901 111 222",
                address_vi="Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Xưởng bị khoá.",
                opening_hours="08:00 - 17:00",
                is_verified=True,
                is_active=False,
            )
            ws_d = Workshop(
                owner_user_id=u_d.id,
                slug="xuong-chua-duyet-sp",
                name_vi="Xưởng Chưa Xác Minh",
                artisan_name="Nghệ nhân Chưa Duyệt",
                phone="0902 111 222",
                address_vi="Xóm 4, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Xưởng chưa xác minh.",
                opening_hours="08:00 - 17:00",
                is_verified=False,
                is_active=True,
            )
            db.add_all([ws_a, ws_b, ws_c, ws_d])
            db.flush()

            m1 = _create_media(db, owner_user_id=u_a.id, stem="am_sen")
            m2 = _create_media(db, owner_user_id=u_a.id, stem="binh_ran")
            m3 = _create_media(db, owner_user_id=u_b.id, stem="am_ngoc")

            p1 = Product(
                workshop_id=ws_a.id,
                category_id=am_chen.id,
                slug="am-tra-men-lam-ve-sen",
                name_vi="Ấm trà men lam vẽ sen",
                name_en="Cobalt Glaze Lotus Tea Set",
                description_vi="Bộ ấm chén vẽ tay hoạ tiết hoa sen cổ truyền Bát Tràng.",
                description_en="Hand-painted lotus motif tea set fired in Bát Tràng.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=1_200_000,
                dimensions="Cao 12cm",
                cover_media_id=m1.id,
                is_published=True,
                created_at=base_time,
            )
            p2 = Product(
                workshop_id=ws_a.id,
                category_id=binh_hoa.id,
                slug="binh-hoa-men-ran-co",
                name_vi="Bình hoa men rạn cổ",
                name_en="Antique Crackle Glaze Vase",
                description_vi="Bình gốm men rạn đắp nổi thủ công sắc nét.",
                description_en="Handcrafted relief crackle glaze ceramic vase.",
                glaze_type=GlazeType.MEN_RAN.value,
                price_vnd=650_000,
                dimensions="Cao 28cm",
                cover_media_id=m2.id,
                is_published=True,
                created_at=base_time + timedelta(hours=1),
            )
            p3 = Product(
                workshop_id=ws_b.id,
                category_id=am_chen.id,
                slug="bo-am-men-ngoc-truc-lam",
                name_vi="Bộ ấm men ngọc trúc lâm",
                name_en=None,
                description_vi="Men ngọc sâu bóng, nung khử ở 1280 độ C.",
                description_en=None,
                glaze_type=GlazeType.MEN_NGOC.value,
                price_vnd=2_400_000,
                dimensions="Cao 14cm",
                cover_media_id=m3.id,
                is_published=True,
                created_at=base_time + timedelta(hours=2),
            )
            p_draft = Product(
                workshop_id=ws_a.id,
                category_id=am_chen.id,
                slug="san-pham-nhap-bi-an",
                name_vi="Sản phẩm nháp đang ẩn",
                description_vi="Không được phép hiển thị công khai.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=500_000,
                is_published=False,
                created_at=base_time + timedelta(hours=3),
            )
            p_locked = Product(
                workshop_id=ws_c.id,
                category_id=am_chen.id,
                slug="san-pham-xuong-khoa",
                name_vi="Sản phẩm thuộc xưởng khoá",
                description_vi="Thuộc xưởng bị khoá, không hiển thị công khai.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=400_000,
                is_published=True,
                created_at=base_time + timedelta(hours=4),
            )
            p_unverified = Product(
                workshop_id=ws_d.id,
                category_id=am_chen.id,
                slug="san-pham-xuong-chua-duyet",
                name_vi="Sản phẩm xưởng chưa duyệt",
                description_vi="Thuộc xưởng chưa xác minh, không hiển thị công khai.",
                glaze_type=GlazeType.MEN_LAM.value,
                price_vnd=300_000,
                is_published=True,
                created_at=base_time + timedelta(hours=5),
            )
            db.add_all([p1, p2, p3, p_draft, p_locked, p_unverified])
            db.flush()
            db.add_all(
                [
                    ProductMedia(product_id=p1.id, media_asset_id=m1.id, sort_order=0),
                    ProductMedia(product_id=p2.id, media_asset_id=m2.id, sort_order=0),
                    ProductMedia(product_id=p3.id, media_asset_id=m3.id, sort_order=0),
                ]
            )
            db.commit()
    finally:
        engine.dispose()

    return SeededCatalog(
        ws_a_slug="xuong-men-lam-co",
        ws_b_slug="xuong-men-ngoc-an",
        p1_slug="am-tra-men-lam-ve-sen",
        p2_slug="binh-hoa-men-ran-co",
        p3_slug="bo-am-men-ngoc-truc-lam",
        draft_slug="san-pham-nhap-bi-an",
        locked_slug="san-pham-xuong-khoa",
        unverified_slug="san-pham-xuong-chua-duyet",
    )


def test_public_products_api_filters_sorts_paginates_and_hides_non_public_items(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_explore_catalog(clean_auth_db)

    with make_client() as client:
        # Default VI list: newest first, ONLY published products from verified+active workshops
        vi_resp = client.get("/api/products")
        assert vi_resp.status_code == 200
        body = vi_resp.json()
        assert body["error"] is None
        assert body["meta"] == {
            "page": 1,
            "page_size": 12,
            "total": 3,
            "total_pages": 1,
        }

        slugs = [item["slug"] for item in body["data"]]
        assert slugs == [seeded.p3_slug, seeded.p2_slug, seeded.p1_slug]
        for hidden in (seeded.draft_slug, seeded.locked_slug, seeded.unverified_slug):
            assert hidden not in slugs

        by_slug = {item["slug"]: item for item in body["data"]}
        p1 = by_slug[seeded.p1_slug]
        assert p1["name"] == "Ấm trà men lam vẽ sen"
        assert p1["price_vnd"] == 1_200_000
        assert p1["price_formatted"] == "1.200.000 đ"
        assert p1["workshop_name"] == "Xưởng Gốm Men Lam Cổ"
        assert p1["workshop_slug"] == seeded.ws_a_slug
        assert p1["category_name"] == "Ấm chén"
        assert p1["glaze_label"] == "Men lam"
        assert p1["url"] == f"/san-pham/{seeded.p1_slug}"
        assert p1["cover_image"] == {
            "thumb_url": "/media/product/am_sen_thumb.webp",
            "medium_url": "/media/product/am_sen_medium.webp",
            "large_url": "/media/product/am_sen_large.webp",
        }

        # EN locale localizes EN products & falls back to VI when EN fields are blank
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get("/api/products")
        assert en_resp.status_code == 200
        en_by_slug = {item["slug"]: item for item in en_resp.json()["data"]}
        assert en_by_slug[seeded.p1_slug]["name"] == "Cobalt Glaze Lotus Tea Set"
        assert en_by_slug[seeded.p1_slug]["price_formatted"] == "1,200,000 VND"
        assert en_by_slug[seeded.p1_slug]["workshop_name"] == "Heritage Cobalt Workshop"
        assert en_by_slug[seeded.p1_slug]["category_name"] == "Tea Sets"
        assert en_by_slug[seeded.p1_slug]["glaze_label"] == "Cobalt glaze"
        assert en_by_slug[seeded.p3_slug]["name"] == "Bộ ấm men ngọc trúc lâm"
        assert en_by_slug[seeded.p3_slug]["workshop_name"] == "Xưởng Men Ngọc An"

        # Individual and combined filters
        ws_resp = client.get("/api/products", params={"workshop": seeded.ws_a_slug})
        assert [i["slug"] for i in ws_resp.json()["data"]] == [
            seeded.p2_slug,
            seeded.p1_slug,
        ]

        cat_resp = client.get("/api/products", params={"category": "am-chen"})
        assert [i["slug"] for i in cat_resp.json()["data"]] == [
            seeded.p3_slug,
            seeded.p1_slug,
        ]

        glaze_resp = client.get("/api/products", params={"glaze": "men_lam"})
        assert [i["slug"] for i in glaze_resp.json()["data"]] == [seeded.p1_slug]

        q_desc = client.get("/api/products", params={"q": "hoa sen"})
        assert [i["slug"] for i in q_desc.json()["data"]] == [seeded.p1_slug]

        q_en_name = client.get("/api/products", params={"q": "Antique Crackle"})
        assert [i["slug"] for i in q_en_name.json()["data"]] == [seeded.p2_slug]

        q_en_desc = client.get("/api/products", params={"q": "Hand-painted lotus"})
        assert [i["slug"] for i in q_en_desc.json()["data"]] == [seeded.p1_slug]

        q_ws = client.get("/api/products", params={"q": "Men Ngọc An"})
        assert [i["slug"] for i in q_ws.json()["data"]] == [seeded.p3_slug]

        q_ws_en = client.get("/api/products", params={"q": "Heritage Cobalt"})
        assert [i["slug"] for i in q_ws_en.json()["data"]] == [
            seeded.p2_slug,
            seeded.p1_slug,
        ]

        combo = client.get(
            "/api/products",
            params={
                "workshop": seeded.ws_a_slug,
                "category": "am-chen",
                "glaze": "men_lam",
            },
        )
        assert [i["slug"] for i in combo.json()["data"]] == [seeded.p1_slug]

        # Sorting: price_asc, price_desc, newest
        asc = client.get("/api/products", params={"sort": "price_asc"})
        assert [i["slug"] for i in asc.json()["data"]] == [
            seeded.p2_slug,
            seeded.p1_slug,
            seeded.p3_slug,
        ]
        desc = client.get("/api/products", params={"sort": "price_desc"})
        assert [i["slug"] for i in desc.json()["data"]] == [
            seeded.p3_slug,
            seeded.p1_slug,
            seeded.p2_slug,
        ]

        # Pagination
        p1_resp = client.get("/api/products", params={"page": 1, "page_size": 2})
        p2_resp = client.get("/api/products", params={"page": 2, "page_size": 2})
        assert p1_resp.json()["meta"] == {
            "page": 1,
            "page_size": 2,
            "total": 3,
            "total_pages": 2,
        }
        assert p2_resp.json()["meta"] == {
            "page": 2,
            "page_size": 2,
            "total": 3,
            "total_pages": 2,
        }
        assert len(p1_resp.json()["data"]) == 2
        assert len(p2_resp.json()["data"]) == 1

        # Empty query strings fall back cleanly to defaults
        empty_q = client.get(
            "/api/products",
            params={
                "workshop": "",
                "category": "",
                "glaze": "",
                "q": "",
                "sort": "",
                "page": "",
                "page_size": "",
            },
        )
        assert empty_q.status_code == 200
        assert empty_q.json()["meta"]["total"] == 3

        # Invalid enum / bounds rejected with 422
        assert client.get("/api/products", params={"sort": "cheapest"}).status_code == 422
        assert client.get("/api/products", params={"glaze": "men_bay"}).status_code == 422
        assert client.get("/api/products", params={"page": 0}).status_code == 422
        assert client.get("/api/products", params={"page_size": 0}).status_code == 422
        assert client.get("/api/products", params={"page_size": 99}).status_code == 422


def test_explore_catalog_ssr_renders_filtered_cards_bilingual_and_empty_state(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_explore_catalog(clean_auth_db)

    with make_client() as client:
        vi_resp = client.get("/kham-pha")
        assert vi_resp.status_code == 200
        assert vi_resp.headers["content-type"].startswith("text/html")
        vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
        assert "cookie" in vary_values

        vi_html = vi_resp.text
        vi_plain = vi_html.replace("\u00a0", " ")
        assert "Ấm trà men lam vẽ sen" in vi_plain
        assert "Bình hoa men rạn cổ" in vi_plain
        assert "Bộ ấm men ngọc trúc lâm" in vi_plain
        assert "1.200.000 đ" in vi_plain
        assert "Xưởng đã xác minh" in vi_plain
        assert "surface-card-interactive" in vi_html
        assert "group-hover:scale-105" in vi_html
        assert "mt-auto" in vi_html
        assert 'srcset="/media/product/am_sen_thumb.webp 400w,' in vi_html
        assert 'loading="lazy"' in vi_html
        assert f'href="/san-pham/{seeded.p1_slug}"' in vi_html
        assert "/static/js/catalog_explore.js" in vi_html
        assert "data-explore-root" in vi_html

        for hidden in (
            "Sản phẩm nháp đang ẩn",
            "Sản phẩm thuộc xưởng khoá",
            "Sản phẩm xưởng chưa duyệt",
            seeded.draft_slug,
            seeded.locked_slug,
            seeded.unverified_slug,
        ):
            assert hidden not in vi_plain

        # Deep-linked SSR URL with query params renders matching subset immediately
        deep = client.get(
            "/kham-pha",
            params={
                "workshop": seeded.ws_a_slug,
                "category": "am-chen",
                "glaze": "men_lam",
                "sort": "price_asc",
            },
        )
        assert deep.status_code == 200
        assert "Ấm trà men lam vẽ sen" in deep.text
        assert "Bình hoa men rạn cổ" not in deep.text
        assert "Bộ ấm men ngọc trúc lâm" not in deep.text

        # Empty state with no-JS-compatible reset link
        empty = client.get("/kham-pha", params={"q": "khong-ton-tai-xyz"})
        assert empty.status_code == 200
        assert "Ấm trà men lam vẽ sen" not in empty.text
        assert 'href="/kham-pha"' in empty.text
        assert "data-explore-reset" in empty.text

        # English SSR localizes EN items & falls back to VI for VI-only items
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get("/kham-pha")
        assert en_resp.status_code == 200
        en_plain = en_resp.text.replace("\u00a0", " ")
        assert "Verified Workshop" in en_plain
        assert "Cobalt Glaze Lotus Tea Set" in en_plain
        assert "1,200,000 VND" in en_plain
        assert "Bộ ấm men ngọc trúc lâm" in en_plain
        assert "Xưởng Men Ngọc An" in en_plain


def test_products_explore_supports_accent_insensitive_nfd_and_escapes_wildcards(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_explore_catalog(clean_auth_db)

    with make_client() as client:
        for query in (
            "am tra men lam",
            "AM TRA MEN LAM",
            unicodedata.normalize("NFD", "Ấm trà men lam"),
            "xuong gom men lam",
        ):
            resp = client.get("/api/products", params={"q": query})
            assert resp.status_code == 200, query
            slugs = [item["slug"] for item in resp.json()["data"]]
            assert seeded.p1_slug in slugs

        for query in (
            "BINH HOA MEN RAN",
            unicodedata.normalize("NFD", "Bình hoa men rạn"),
        ):
            resp = client.get("/api/products", params={"q": query})
            assert resp.status_code == 200, query
            assert [item["slug"] for item in resp.json()["data"]] == [seeded.p2_slug]

        # SSR /kham-pha renders matching products for unaccented queries
        ssr_resp = client.get("/kham-pha", params={"q": "binh hoa men ran"})
        assert ssr_resp.status_code == 200
        assert "Bình hoa men rạn cổ" in ssr_resp.text.replace("\u00a0", " ")

        # Wildcards %, _, \ are escaped literally and never leak all products
        for wildcard in ("%", "_", "\\"):
            resp = client.get("/api/products", params={"q": wildcard})
            assert resp.status_code == 200, wildcard
            assert resp.json()["data"] == []
