"""Integration tests for header search autocomplete API & shell (Issue #19)."""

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
from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind
from tests.conftest import ClientFactory


@dataclass(frozen=True)
class SeededSearchData:
    """Identifiers for seeded public and hidden search fixtures."""

    public_product_slugs: tuple[str, ...]
    public_workshop_slugs: tuple[str, ...]
    vi_only_product_slug: str
    vi_only_workshop_slug: str
    draft_product_slug: str
    locked_product_slug: str
    unverified_product_slug: str
    locked_workshop_slug: str
    unverified_workshop_slug: str


def _create_thumb_asset(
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
        size_bytes=22_000,
        thumb_path=f"{category.value}/{stem}_thumb.webp",
        medium_path=f"{category.value}/{stem}_medium.webp",
        large_path=f"{category.value}/{stem}_large.webp",
    )
    db.add(asset)
    db.flush()
    return asset


def _seed_search_fixtures(database_url: str) -> SeededSearchData:
    """Seed 7 matching products, 5 matching workshops, plus draft/locked/unverified records."""
    pw = Argon2PasswordHasher().hash("ValidPassword1")
    base_time = datetime(2026, 11, 20, 9, 0, 0, tzinfo=UTC)

    public_ws_slugs: list[str] = []
    public_prod_slugs: list[str] = []

    engine = create_engine(database_url)
    try:
        with Session(engine) as db:
            am_chen = db.scalar(select(Category).where(Category.slug == "am-chen"))
            assert am_chen is not None

            # 5 verified active workshops matching keyword "Sen" / "Lotus"
            verified_workshops: list[Workshop] = []
            for idx in range(1, 6):
                owner = User(
                    email=f"search-ws-{idx}@battrang.vn",
                    full_name=f"Nghệ nhân Sen {idx}",
                    password_hash=pw,
                    role=UserRole.ARTISAN.value,
                    is_active=True,
                )
                db.add(owner)
                db.flush()

                ws_asset = _create_thumb_asset(
                    db,
                    owner_user_id=owner.id,
                    category=MediaCategory.WORKSHOP,
                    stem=f"ws_sen_{idx}",
                )
                is_vi_only = idx == 5
                slug = f"xuong-sen-co-{idx}"
                ws = Workshop(
                    owner_user_id=owner.id,
                    slug=slug,
                    name_vi=f"Xưởng Gốm Hoa Sen {idx}",
                    name_en=None if is_vi_only else f"Lotus Ceramic Studio {idx}",
                    artisan_name=f"Nghệ nhân Sen {idx}",
                    phone=f"091200000{idx}",
                    address_vi="Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
                    address_en="Hamlet 3, Bát Tràng Commune, Hanoi",
                    history_vi="Lò gốm truyền thống tại Xã Bát Tràng.",
                    opening_hours="08:00 - 17:30",
                    cover_media_id=None if is_vi_only else ws_asset.id,
                    is_verified=True,
                    is_active=True,
                    created_at=base_time + timedelta(minutes=idx),
                )
                db.add(ws)
                db.flush()
                if is_vi_only:
                    db.add(
                        WorkshopMedia(
                            workshop_id=ws.id,
                            media_asset_id=ws_asset.id,
                            kind=WorkshopMediaKind.GALLERY.value,
                            sort_order=0,
                        )
                    )
                    db.flush()
                verified_workshops.append(ws)
                public_ws_slugs.append(slug)

            # Locked workshop (is_active=False) & unverified workshop (is_verified=False)
            u_locked = User(
                email="search-locked@battrang.vn",
                full_name="Nghệ nhân Sen Khoá",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=False,
            )
            u_unverified = User(
                email="search-unverified@battrang.vn",
                full_name="Nghệ nhân Sen Chưa Duyệt",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add_all([u_locked, u_unverified])
            db.flush()

            ws_locked = Workshop(
                owner_user_id=u_locked.id,
                slug="xuong-sen-bi-khoa",
                name_vi="Xưởng Gốm Hoa Sen Bị Khoá",
                name_en="Locked Lotus Workshop",
                artisan_name="Nghệ nhân Sen Khoá",
                phone="0900111222",
                address_vi="Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Bị khoá.",
                opening_hours="08:00 - 17:00",
                is_verified=True,
                is_active=False,
                created_at=base_time + timedelta(hours=2),
            )
            ws_unverified = Workshop(
                owner_user_id=u_unverified.id,
                slug="xuong-sen-chua-duyet",
                name_vi="Xưởng Gốm Hoa Sen Chưa Duyệt",
                name_en="Unverified Lotus Workshop",
                artisan_name="Nghệ nhân Sen Chưa Duyệt",
                phone="0900333444",
                address_vi="Xóm 4, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Chưa duyệt.",
                opening_hours="08:00 - 17:00",
                is_verified=False,
                is_active=True,
                created_at=base_time + timedelta(hours=3),
            )
            db.add_all([ws_locked, ws_unverified])
            db.flush()

            # 7 published products matching "Sen" / "Lotus" (newest #7 is VI-only for fallback test)
            primary_ws = verified_workshops[0]
            vi_only_ws = verified_workshops[4]
            for idx in range(1, 8):
                target_ws = vi_only_ws if idx == 7 else primary_ws
                p_asset = _create_thumb_asset(
                    db,
                    owner_user_id=target_ws.owner_user_id,
                    category=MediaCategory.PRODUCT,
                    stem=f"prod_sen_{idx}",
                )
                slug = f"am-tra-sen-{idx}"
                prod = Product(
                    workshop_id=target_ws.id,
                    category_id=am_chen.id,
                    slug=slug,
                    name_vi=f"Ấm trà men lam vẽ Sen {idx}",
                    name_en=None if idx == 7 else f"Cobalt Lotus Tea Set {idx}",
                    description_vi=f"Tác phẩm vẽ hoa sen thủ công số {idx}.",
                    description_en=(None if idx == 7 else f"Hand-painted lotus teapot #{idx}."),
                    glaze_type=GlazeType.MEN_LAM.value,
                    price_vnd=1_000_000 + idx * 100_000,
                    cover_media_id=None if idx == 7 else p_asset.id,
                    is_published=True,
                    created_at=base_time + timedelta(minutes=10 + idx),
                )
                db.add(prod)
                db.flush()
                if idx == 7:
                    db.add(
                        ProductMedia(product_id=prod.id, media_asset_id=p_asset.id, sort_order=0)
                    )
                    db.flush()
                public_prod_slugs.append(slug)

            # Non-public products that MUST NEVER be suggested
            db.add_all(
                [
                    Product(
                        workshop_id=primary_ws.id,
                        category_id=am_chen.id,
                        slug="am-tra-sen-nhap",
                        name_vi="Ấm trà Hoa Sen Nháp",
                        name_en="Draft Lotus Tea Set",
                        description_vi="Sản phẩm nháp không công khai.",
                        glaze_type=GlazeType.MEN_LAM.value,
                        price_vnd=500_000,
                        is_published=False,
                        created_at=base_time + timedelta(hours=4),
                    ),
                    Product(
                        workshop_id=ws_locked.id,
                        category_id=am_chen.id,
                        slug="am-tra-sen-xuong-khoa",
                        name_vi="Ấm trà Hoa Sen Xưởng Khoá",
                        name_en="Locked Workshop Lotus Tea Set",
                        description_vi="Thuộc xưởng khoá.",
                        glaze_type=GlazeType.MEN_LAM.value,
                        price_vnd=500_000,
                        is_published=True,
                        created_at=base_time + timedelta(hours=5),
                    ),
                    Product(
                        workshop_id=ws_unverified.id,
                        category_id=am_chen.id,
                        slug="am-tra-sen-chua-duyet",
                        name_vi="Ấm trà Hoa Sen Xưởng Chưa Duyệt",
                        name_en="Unverified Workshop Lotus Tea Set",
                        description_vi="Thuộc xưởng chưa duyệt.",
                        glaze_type=GlazeType.MEN_LAM.value,
                        price_vnd=500_000,
                        is_published=True,
                        created_at=base_time + timedelta(hours=6),
                    ),
                ]
            )
            db.commit()
    finally:
        engine.dispose()

    return SeededSearchData(
        public_product_slugs=tuple(public_prod_slugs),
        public_workshop_slugs=tuple(public_ws_slugs),
        vi_only_product_slug="am-tra-sen-7",
        vi_only_workshop_slug="xuong-sen-co-5",
        draft_product_slug="am-tra-sen-nhap",
        locked_product_slug="am-tra-sen-xuong-khoa",
        unverified_product_slug="am-tra-sen-chua-duyet",
        locked_workshop_slug="xuong-sen-bi-khoa",
        unverified_workshop_slug="xuong-sen-chua-duyet",
    )


def test_search_suggest_api_caps_localizes_and_excludes_hidden_records(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_search_fixtures(clean_auth_db)

    with make_client() as client:
        # Fast-path empty responses for missing, blank, or >100-char queries
        for query_params in [{}, {"q": ""}, {"q": "   "}, {"q": "a" * 101}]:
            empty_resp = client.get("/api/search/suggest", params=query_params)
            assert empty_resp.status_code == 200
            body = empty_resp.json()
            assert body["error"] is None
            assert body["data"] == {"products": [], "workshops": []}

        # Case-insensitive VI match returns at most 5 products and 3 workshops
        vi_resp = client.get("/api/search/suggest", params={"q": "sEn"})
        assert vi_resp.status_code == 200
        vi_data = vi_resp.json()["data"]
        products = vi_data["products"]
        workshops = vi_data["workshops"]
        assert len(products) == 5
        assert len(workshops) == 3

        product_slugs = [item["slug"] for item in products]
        workshop_slugs = [item["slug"] for item in workshops]
        for hidden_prod in (
            seeded.draft_product_slug,
            seeded.locked_product_slug,
            seeded.unverified_product_slug,
        ):
            assert hidden_prod not in product_slugs
        for hidden_ws in (seeded.locked_workshop_slug, seeded.unverified_workshop_slug):
            assert hidden_ws not in workshop_slugs

        # Verify exact payload contract on first product and workshop
        first_prod = products[0]
        assert first_prod["slug"] == "am-tra-sen-7"
        assert first_prod["name"] == "Ấm trà men lam vẽ Sen 7"
        assert first_prod["price_formatted"] == "1.700.000 đ"
        assert first_prod["workshop_name"] == "Xưởng Gốm Hoa Sen 5"
        assert first_prod["thumb_url"] == "/media/product/prod_sen_7_thumb.webp"
        assert first_prod["url"] == "/san-pham/am-tra-sen-7"

        first_ws = workshops[0]
        assert first_ws["slug"] == "xuong-sen-co-5"
        assert first_ws["name"] == "Xưởng Gốm Hoa Sen 5"
        assert first_ws["artisan_name"] == "Nghệ nhân Sen 5"
        assert first_ws["is_verified"] is True
        assert first_ws["thumb_url"] == "/media/workshop/ws_sen_5_thumb.webp"
        assert first_ws["url"] == "/xuong/xuong-sen-co-5"

        # Case-insensitive EN search matches _en columns and formats VND in EN
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get("/api/search/suggest", params={"q": "lOtUs"})
        assert en_resp.status_code == 200
        en_data = en_resp.json()["data"]
        assert len(en_data["products"]) == 5
        assert len(en_data["workshops"]) == 3
        assert en_data["products"][0]["name"] == "Cobalt Lotus Tea Set 6"
        assert en_data["products"][0]["price_formatted"] == "1,600,000 VND"
        assert en_data["products"][0]["workshop_name"] == "Lotus Ceramic Studio 1"
        assert en_data["workshops"][0]["name"] == "Lotus Ceramic Studio 4"

        # VI-only records still fall back to VI when queried in EN locale
        en_fallback = client.get("/api/search/suggest", params={"q": "Sen 7"})
        assert en_fallback.status_code == 200
        fb_products = en_fallback.json()["data"]["products"]
        assert len(fb_products) == 1
        assert fb_products[0]["name"] == "Ấm trà men lam vẽ Sen 7"
        assert fb_products[0]["workshop_name"] == "Xưởng Gốm Hoa Sen 5"
        assert fb_products[0]["price_formatted"] == "1,700,000 VND"

        # SQL LIKE wildcard characters are treated literally, not as wildcards
        wildcard_resp = client.get("/api/search/suggest", params={"q": "%%%"})
        assert wildcard_resp.status_code == 200
        assert wildcard_resp.json()["data"] == {"products": [], "workshops": []}

        # Boundary query lengths (1 and 100 chars) are accepted cleanly
        one_char = client.get("/api/search/suggest", params={"q": "S"})
        assert one_char.status_code == 200
        assert len(one_char.json()["data"]["products"]) == 5

        hundred_chars = client.get("/api/search/suggest", params={"q": "x" * 100})
        assert hundred_chars.status_code == 200
        assert hundred_chars.json()["data"] == {"products": [], "workshops": []}

        # Matches artisan_name and product description_en
        artisan_match = client.get("/api/search/suggest", params={"q": "Nghệ nhân Sen 3"})
        assert [w["slug"] for w in artisan_match.json()["data"]["workshops"]] == ["xuong-sen-co-3"]

        desc_match = client.get("/api/search/suggest", params={"q": "teapot #2"})
        assert [p["slug"] for p in desc_match.json()["data"]["products"]] == ["am-tra-sen-2"]


def test_public_header_renders_desktop_search_modal_trigger_and_mobile_search_bar(
    make_client: ClientFactory,
) -> None:
    with make_client() as client:
        vi_resp = client.get("/")
        assert vi_resp.status_code == 200
        html = vi_resp.text
        header_html = html.split("<header", 1)[1].split("</header>", 1)[0]
        desktop_bar_html = header_html.split('id="mobile-nav"', 1)[0]
        mobile_nav_html = header_html.split('id="mobile-nav"', 1)[1]

        # Desktop header keeps a compact trigger button (no fixed <input> cramping 1280px)
        assert "data-search-modal-open" in desktop_bar_html
        assert 'aria-controls="header-search-modal"' in desktop_bar_html
        assert 'aria-expanded="false"' in desktop_bar_html
        assert 'type="search"' not in desktop_bar_html

        # Mobile drawer renders full-width ARIA combobox search input
        assert 'action="/kham-pha"' in mobile_nav_html
        assert 'role="combobox"' in mobile_nav_html
        assert 'aria-controls="mobile-search-listbox"' in mobile_nav_html
        assert 'id="mobile-search-listbox"' in mobile_nav_html
        assert 'role="listbox"' in mobile_nav_html

        # Floating search modal with ARIA combobox & listbox + autocomplete module script
        assert 'id="header-search-modal"' in html
        assert 'role="dialog"' in html
        assert 'aria-modal="true"' in html
        assert 'aria-controls="header-search-listbox"' in html
        assert 'id="header-search-listbox"' in html
        assert "/static/js/search_autocomplete.js" in html

        # EN locale localizes trigger, placeholder, and group labels cleanly
        client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = client.get("/")
        assert en_resp.status_code == 200
        en_plain = en_resp.text.replace("\u00a0", " ")
        assert "Open search" in en_plain
        assert "Ceramics" in en_plain
        assert "Workshops" in en_plain


def test_search_suggest_supports_accent_insensitive_nfd_and_escapes_wildcards(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    pw = Argon2PasswordHasher().hash("ValidPassword1")
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            do_tho_cat = db.scalar(select(Category).where(Category.slug == "do-tho"))
            assert do_tho_cat is not None

            owner = User(
                email="fold-search@battrang.vn",
                full_name="Nghệ nhân Đại Cát",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add(owner)
            db.flush()
            ws = Workshop(
                owner_user_id=owner.id,
                slug="xuong-an-gom-fold",
                name_vi="Xưởng An Gốm",
                artisan_name="Nghệ nhân Đại Cát",
                phone="0912333444",
                address_vi="Xóm 1, Xã Bát Tràng, Thành phố Hà Nội",
                history_vi="Gốm truyền thống Xã Bát Tràng.",
                opening_hours="08:00 - 17:30",
                is_verified=True,
                is_active=True,
            )
            db.add(ws)
            db.flush()
            db.add_all(
                [
                    Product(
                        workshop_id=ws.id,
                        category_id=do_tho_cat.id,
                        slug="binh-hoa-men-lam-co-fold",
                        name_vi="Bình hoa men lam cổ",
                        description_vi="Bình hoa vẽ tay thủ công.",
                        glaze_type=GlazeType.MEN_LAM.value,
                        price_vnd=1_500_000,
                        is_published=True,
                    ),
                    Product(
                        workshop_id=ws.id,
                        category_id=do_tho_cat.id,
                        slug="do-tho-men-ran-fold",
                        name_vi="Đồ thờ men rạn",
                        description_vi="Lư hương men rạn cổ truyền.",
                        glaze_type=GlazeType.MEN_RAN.value,
                        price_vnd=2_800_000,
                        is_published=True,
                    ),
                    Product(
                        workshop_id=ws.id,
                        category_id=do_tho_cat.id,
                        slug="special-wildcard-fold",
                        name_vi=r"Mẫu gốm 100%_đặc\biệt",
                        description_vi="Kiểm tra escape wildcard.",
                        glaze_type=GlazeType.GOM_MOC.value,
                        price_vnd=500_000,
                        is_published=True,
                    ),
                ]
            )
            db.commit()
    finally:
        engine.dispose()

    with make_client() as client:
        for query in (
            "an gom",
            "An GoM",
            "dai cat",
            "DAI CAT",
            unicodedata.normalize("NFD", "Xưởng An Gốm"),
        ):
            resp = client.get("/api/search/suggest", params={"q": query})
            assert resp.status_code == 200, query
            assert [w["slug"] for w in resp.json()["data"]["workshops"]] == ["xuong-an-gom-fold"]

        for query in (
            "binh hoa men lam",
            "BINH HOA MEN LAM",
            unicodedata.normalize("NFD", "Bình hoa"),
        ):
            resp = client.get("/api/search/suggest", params={"q": query})
            assert resp.status_code == 200, query
            assert [p["slug"] for p in resp.json()["data"]["products"]] == [
                "binh-hoa-men-lam-co-fold"
            ]

        for query in ("do tho", "DO THO", unicodedata.normalize("NFD", "Đồ thờ")):
            resp = client.get("/api/search/suggest", params={"q": query})
            assert resp.status_code == 200, query
            assert [p["slug"] for p in resp.json()["data"]["products"]] == ["do-tho-men-ran-fold"]

        # Wildcards %, _, \ match only literal occurrences and never dump all rows
        for bare_wild in ("%", "_", "\\"):
            resp = client.get("/api/search/suggest", params={"q": bare_wild})
            assert resp.status_code == 200, bare_wild
            assert [p["slug"] for p in resp.json()["data"]["products"]] == ["special-wildcard-fold"]
            assert resp.json()["data"]["workshops"] == []

        for non_matching in ("%%%", "___", "\\\\"):
            resp = client.get("/api/search/suggest", params={"q": non_matching})
            assert resp.status_code == 200, non_matching
            assert resp.json()["data"] == {"products": [], "workshops": []}
