"""Public exhibition selection, translations and empty states for the homepage."""

from pathlib import Path

from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models.product import Product
from app.models.workshop import Workshop
from tests.conftest import ClientFactory
from tests.test_product_detail import _seed_detail_catalog


def test_homepage_selects_public_workshops_and_featured_products_in_both_languages(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    seeded = _seed_detail_catalog(clean_auth_db)
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            older = db.scalars(select(Product).where(Product.slug == seeded.vi_only_slug)).one()
            older.is_featured = True
            shop = db.scalars(select(Workshop).where(Workshop.slug == seeded.ws_a_slug)).one()
            main = db.scalars(select(Product).where(Product.slug == seeded.main_slug)).one()
            shop.cover_media_id = main.cover_media_id
            db.commit()
    finally:
        engine.dispose()

    with make_client() as client:
        for lang, shop_name, price in (
            ("vi", "Xưởng Gốm Men Lam Hùng", "1.450.000 đ"),
            ("en", "Hung Cobalt Ceramic Workshop", "1,450,000 VND"),
        ):
            client.cookies.set("vcraft_lang", lang)
            response = client.get("/")
            assert response.status_code == 200
            html = response.text.replace("\u00a0", " ")
            workshops = html.split('id="workshops-heading"')[1].split("</section>")[0]
            products = html.split('id="products-heading"')[1].split("</section>")[0]
            assert shop_name in workshops and f'href="/xuong/{seeded.ws_a_slug}"' in workshops
            assert "srcset=" in workshops and "srcset=" in products
            assert workshops.count("<article") == 3 and products.count("<article") == 4
            assert (
                "xuong-khoa-detail" not in workshops and "xuong-chua-duyet-detail" not in workshops
            )
            assert products.index(seeded.vi_only_slug) < products.index(seeded.main_slug)
            assert "Bộ ấm men ngọc cổ truyền" in products and price in products
            for hidden in (seeded.draft_slug, seeded.locked_slug, seeded.unverified_slug):
                assert hidden not in html


def test_empty_exhibition_keeps_navigation_and_a_real_hero(make_client: ClientFactory) -> None:
    with make_client() as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "<article" not in page.text
        for href in ("/xuong", "/kham-pha", "/ban-do", "/yeu-cau-bao-gia/tao"):
            assert f'href="{href}"' in page.text
        assert "/static/img/hero-battrang.webp" in page.text
        path = Path(__file__).resolve().parents[1] / "app/static/img/hero-battrang.webp"
        with Image.open(path) as image:
            assert image.format == "WEBP" and image.width >= 1000
