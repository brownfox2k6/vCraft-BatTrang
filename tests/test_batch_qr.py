"""Tests for ProductionBatch QR PNG generation, API, product card, and Artisan workspace (#23)."""

import io
import json
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import segno
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Argon2PasswordHasher
from app.models.auth import User, UserRole
from app.models.batch import BatchProduct, BatchStatus, BatchType, ProductionBatch
from app.models.product import Category, GlazeType, Product
from app.models.workshop import Workshop
from app.services.batch_qr_service import BatchQrService
from tests.conftest import ClientFactory


@contextmanager
def _db_session(db_url: str) -> Iterator[Session]:
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


@dataclass(frozen=True)
class SeededQrFixture:
    """Seeded workshop, products, and production batch for QR tests."""

    workshop_id: uuid.UUID
    product_slugs: tuple[str, str, str]
    product_ids: tuple[uuid.UUID, uuid.UUID, uuid.UUID]
    batch_code: str
    batch_id: uuid.UUID


def _seed_qr_fixture(db_url: str, *, batch_code: str = "BT-023") -> SeededQrFixture:
    pw = Argon2PasswordHasher().hash("ValidPassword1")
    with _db_session(db_url) as db:
        am_chen = db.scalar(select(Category).where(Category.slug == "am-chen"))
        assert am_chen is not None

        user = User(
            email="qr-artisan@battrang.vn",
            full_name="Nghệ nhân QR Bát Tràng",
            password_hash=pw,
            role=UserRole.ARTISAN.value,
            is_active=True,
        )
        db.add(user)
        db.flush()

        ws = Workshop(
            owner_user_id=user.id,
            slug="xuong-gom-qr-test",
            name_vi="Xưởng Gốm QR Bát Tràng",
            name_en="Bat Trang QR Studio",
            artisan_name=user.full_name,
            phone="0912345678",
            address_vi="Xóm 4, Xã Bát Tràng, Thành phố Hà Nội",
            address_en="Hamlet 4, Bát Tràng Commune, Hanoi",
            history_vi="Xưởng chế tác gốm men lam truyền thống tại Xã Bát Tràng.",
            opening_hours="08:00 - 17:30",
            is_verified=True,
            is_active=True,
        )
        db.add(ws)
        db.flush()

        p1 = Product(
            workshop_id=ws.id,
            category_id=am_chen.id,
            slug="am-tra-sen-qr-1",
            name_vi="Ấm trà sen men lam QR 1",
            name_en="Cobalt Lotus Teapot QR 1",
            description_vi="Tác phẩm ấm trà men lam gắn mã truy xuất nguồn gốc.",
            glaze_type=GlazeType.MEN_LAM.value,
            price_vnd=1_450_000,
            is_published=True,
        )
        p2 = Product(
            workshop_id=ws.id,
            category_id=am_chen.id,
            slug="chen-tra-sen-qr-2",
            name_vi="Chén trà sen men lam QR 2",
            name_en="Cobalt Lotus Teacup QR 2",
            description_vi="Tác phẩm chén trà cùng lô nung men lam.",
            glaze_type=GlazeType.MEN_LAM.value,
            price_vnd=650_000,
            is_published=True,
        )
        p3 = Product(
            workshop_id=ws.id,
            category_id=am_chen.id,
            slug="binh-hoa-chua-gan-lo",
            name_vi="Bình hoa chưa gắn lô",
            name_en="Unbatched Ceramic Vase",
            description_vi="Tác phẩm trưng bày chưa thuộc lô sản xuất nào.",
            glaze_type=GlazeType.MEN_RAN.value,
            price_vnd=900_000,
            is_published=True,
        )
        db.add_all([p1, p2, p3])
        db.flush()

        batch = ProductionBatch(
            batch_code=batch_code,
            workshop_id=ws.id,
            batch_type=BatchType.EXHIBITION.value,
            title_vi="Lô nung men lam sen mùa thu",
            title_en="Autumn Cobalt Lotus Kiln Batch",
            quantity=30,
            completed_quantity=18,
            status=BatchStatus.FIRING.value,
        )
        db.add(batch)
        db.flush()

        db.add_all(
            [
                BatchProduct(batch_id=batch.id, product_id=p1.id),
                BatchProduct(batch_id=batch.id, product_id=p2.id),
            ]
        )
        db.commit()

        return SeededQrFixture(
            workshop_id=ws.id,
            product_slugs=(p1.slug, p2.slug, p3.slug),
            product_ids=(p1.id, p2.id, p3.id),
            batch_code=batch.batch_code,
            batch_id=batch.id,
        )


def _extract_qr_matrix_from_png(png_bytes: bytes, *, scale: int, border: int) -> list[list[int]]:
    """Decode PNG bytes via Pillow and sample each QR module center into a 0/1 matrix."""
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    with Image.open(io.BytesIO(png_bytes)) as img:
        assert img.format == "PNG"
        width, height = img.size
        assert width == height
        assert width >= 150
        gray = img.convert("L")
        total_modules = width // scale
        assert total_modules * scale == width
        inner_size = total_modules - (2 * border)
        assert inner_size >= 21

        # Quiet zone corners must be bright white for reliable phone camera scanning
        assert gray.getpixel((0, 0)) == 255
        assert gray.getpixel((width - 1, height - 1)) == 255

        matrix: list[list[int]] = []
        for row_idx in range(inner_size):
            row: list[int] = []
            py = (border + row_idx) * scale + (scale // 2)
            for col_idx in range(inner_size):
                px = (border + col_idx) * scale + (scale // 2)
                pixel = gray.getpixel((px, py))
                assert isinstance(pixel, int)
                row.append(1 if pixel < 128 else 0)
            matrix.append(row)
        return matrix


def test_qr_service_builds_normalized_url_and_encodes_exact_payload() -> None:
    settings = Settings(public_base_url="https://192.168.1.42:8000///")
    assert settings.public_base_url == "https://192.168.1.42:8000"
    service = BatchQrService(settings=settings)

    trace_url = service.build_trace_url("BT-023")
    assert trace_url == "https://192.168.1.42:8000/lo-gom/BT-023"

    png_bytes = service.render_qr_png("BT-023")
    decoded_matrix = _extract_qr_matrix_from_png(
        png_bytes,
        scale=service.scale,
        border=service.border,
    )

    expected_qr = segno.make("https://192.168.1.42:8000/lo-gom/BT-023", error="m")
    expected_matrix = [list(row) for row in expected_qr.matrix]
    assert decoded_matrix == expected_matrix

    wrong_qr = segno.make("http://localhost:8000/lo-gom/BT-023", error="m")
    assert decoded_matrix != [list(row) for row in wrong_qr.matrix]


def test_public_batch_qr_api_returns_png_download_headers_and_404_guards(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_qr_fixture(clean_auth_db, batch_code="BT-023")

    with make_client(public_base_url="https://demo.battrang.vn/") as client:
        # Inline preview mode (default download=0) — public cacheable without Set-Cookie
        resp = client.get(f"/api/batches/{seeded.batch_code}/qr")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/png"
        assert resp.headers.get("cache-control") == "public, max-age=3600"
        assert "set-cookie" not in resp.headers
        assert "cookie" not in (resp.headers.get("vary") or "").lower()
        assert "attachment" not in (resp.headers.get("content-disposition") or "").lower()

        matrix = _extract_qr_matrix_from_png(resp.content, scale=8, border=2)
        expected = segno.make("https://demo.battrang.vn/lo-gom/BT-023", error="m")
        assert matrix == [list(row) for row in expected.matrix]

        # Download mode (download=1)
        dl_resp = client.get(f"/api/batches/{seeded.batch_code}/qr?download=1")
        assert dl_resp.status_code == 200
        assert dl_resp.headers["content-type"] == "image/png"
        assert dl_resp.headers.get("content-disposition") == 'attachment; filename="QR-BT-023.png"'
        assert dl_resp.content == resp.content

        # Unknown batch_code -> 404
        missing = client.get("/api/batches/BT-999/qr")
        assert missing.status_code == 404

        # Unsafe characters outside [A-Za-z0-9_-] -> 404 (never reflected in Content-Disposition)
        unsafe = client.get("/api/batches/BT-023.evil/qr?download=1")
        assert unsafe.status_code == 404


def test_product_detail_displays_shared_qr_card_for_batched_products_and_omits_when_unbatched(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_qr_fixture(clean_auth_db, batch_code="BT-023")

    # Add a newer rfq_order batch linked to p1 to verify exhibition batches are prioritized
    with _db_session(clean_auth_db) as db:
        rfq_batch = ProductionBatch(
            batch_code="BT-RFQ-99",
            workshop_id=seeded.workshop_id,
            batch_type=BatchType.RFQ_ORDER.value,
            title_vi="Lô đơn báo giá riêng",
            title_en="Private RFQ Order Batch",
            quantity=10,
            completed_quantity=2,
            status=BatchStatus.PREPARING.value,
        )
        db.add(rfq_batch)
        db.flush()
        db.add(BatchProduct(batch_id=rfq_batch.id, product_id=seeded.product_ids[0]))
        db.commit()

    with make_client() as client:
        # Both products in BT-023 show the exact same QR card, batch_code, and URLs
        for slug in (seeded.product_slugs[0], seeded.product_slugs[1]):
            resp = client.get(f"/san-pham/{slug}")
            assert resp.status_code == 200
            html = resp.text.replace("\u00a0", " ")
            assert "data-product-batch-qr" in resp.text
            assert 'src="/api/batches/BT-023/qr"' in resp.text
            assert 'href="/lo-gom/BT-023"' in resp.text
            assert "BT-023" in html
            assert "BT-RFQ-99" not in resp.text
            assert "Lô nung men lam sen mùa thu" in html

        # EN locale renders translated batch title & trace CTA
        client.cookies.set("vcraft_lang", "en")
        en_resp = client.get(f"/san-pham/{seeded.product_slugs[0]}")
        assert en_resp.status_code == 200
        en_html = en_resp.text.replace("\u00a0", " ")
        assert "Autumn Cobalt Lotus Kiln Batch" in en_html
        assert 'src="/api/batches/BT-023/qr"' in en_resp.text
        assert 'href="/lo-gom/BT-023"' in en_resp.text

        # Unbatched product omits the QR traceability card
        unbatched_resp = client.get(f"/san-pham/{seeded.product_slugs[2]}")
        assert unbatched_resp.status_code == 200
        assert "data-product-batch-qr" not in unbatched_resp.text
        assert "/api/batches/" not in unbatched_resp.text


def test_artisan_batches_workspace_exposes_qr_urls_and_print_label_sheet(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    seeded = _seed_qr_fixture(clean_auth_db, batch_code="BT-023")

    with make_client() as client:
        login_page = client.get("/dang-nhap")
        assert login_page.status_code == 200
        csrf = client.cookies.get("vcraft_csrf")
        assert csrf
        login_resp = client.post(
            "/api/auth/login",
            json={"email": "qr-artisan@battrang.vn", "password": "ValidPassword1"},
            headers={"X-CSRF-Token": csrf},
        )
        assert login_resp.status_code == 200

        api_batches = client.get("/api/artisan/batches").json()["data"]
        assert len(api_batches) == 1
        batch = api_batches[0]
        assert batch["batch_code"] == seeded.batch_code
        assert batch["qr_url"] == "/api/batches/BT-023/qr"
        assert batch["qr_download_url"] == "/api/batches/BT-023/qr?download=1"
        assert batch["trace_url"] == "/lo-gom/BT-023"

        bootstrap_re = (
            r'<script id="artisan-batches-bootstrap" type="application/json">'
            r"\s*(\{.*?\})\s*</script>"
        )

        vi_page = client.get("/nghe-nhan/lo-san-xuat")
        assert vi_page.status_code == 200
        assert "data-batch-print-sheet" in vi_page.text
        vi_match = re.search(bootstrap_re, vi_page.text, re.DOTALL)
        assert vi_match is not None
        vi_boot = json.loads(vi_match.group(1))
        assert vi_boot["batches"][0]["qr_url"] == "/api/batches/BT-023/qr"
        assert vi_boot["batches"][0]["qr_download_url"] == "/api/batches/BT-023/qr?download=1"
        assert vi_boot["batches"][0]["trace_url"] == "/lo-gom/BT-023"
        assert vi_boot["i18n"]["actions"]["download_qr"].replace("\u00a0", " ") == "Tải PNG"
        assert vi_boot["i18n"]["actions"]["print_label"].replace("\u00a0", " ") == "In tem lô"
        assert vi_boot["i18n"]["actions"]["open_qr_page"].replace("\u00a0", " ") == "Mở trang QR"

        client.cookies.set("vcraft_lang", "en")
        en_page = client.get("/nghe-nhan/lo-san-xuat")
        assert en_page.status_code == 200
        en_match = re.search(bootstrap_re, en_page.text, re.DOTALL)
        assert en_match is not None
        en_boot = json.loads(en_match.group(1))
        assert en_boot["i18n"]["actions"]["download_qr"].replace("\u00a0", " ") == "Download PNG"
        assert en_boot["i18n"]["actions"]["print_label"].replace("\u00a0", " ") == "Print label"
        assert en_boot["i18n"]["actions"]["open_qr_page"].replace("\u00a0", " ") == "Open QR page"
