"""Integration tests for lightweight PWA manifest, service worker, and offline fallback (#32)."""

import uuid
from datetime import date
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.auth import User, UserRole
from app.models.batch import BatchStatus, BatchType, ProductionBatch
from app.models.workshop import Workshop
from tests.conftest import ClientFactory

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_manifest_webmanifest_contract_and_reachable_icons(client: TestClient) -> None:
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    assert "set-cookie" not in response.headers

    manifest = response.json()
    assert manifest["name"] == "vCraft Bát Tràng"
    assert manifest["short_name"] == "vCraft"
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    assert manifest["theme_color"] == "#1E4E79"
    assert manifest["background_color"] == "#FBF7F0"

    icons = manifest["icons"]
    assert isinstance(icons, list) and len(icons) >= 3

    seen_sizes: set[tuple[str, str]] = set()
    for icon in icons:
        icon_resp = client.get(icon["src"])
        assert icon_resp.status_code == 200, f"Unreachable icon: {icon['src']}"
        if icon["type"] == "image/png":
            with Image.open(BytesIO(icon_resp.content)) as img:
                assert img.format == "PNG"
                expected_w, expected_h = (int(part) for part in icon["sizes"].split("x"))
                assert img.size == (expected_w, expected_h)
        seen_sizes.add((icon["sizes"], icon.get("purpose", "any")))

    assert ("192x192", "any") in seen_sizes
    assert ("512x512", "any") in seen_sizes
    assert ("512x512", "maskable") in seen_sizes


def test_service_worker_headers_and_caching_guardrails(client: TestClient) -> None:
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/javascript")
    assert "charset=utf-8" in response.headers["content-type"].lower()
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["service-worker-allowed"] == "/"
    assert "set-cookie" not in response.headers

    source = response.text
    for expected in (
        "vcraft-qr-pages-v1",
        "/offline",
        "/static/css/app.css",
        "/static/js/theme.js",
        "/static/js/layout.js",
        "/static/img/favicon.svg",
        "/lo-gom/",
        "/media/",
        "/api/batches/",
        "no-store",
        "private",
    ):
        assert expected in source, f"Missing expected token in sw.js: {expected}"

    for forbidden_prefix in (
        "/nghe-nhan",
        "/quan-tri",
        "/yeu-cau-bao-gia",
        "/dang-nhap",
        "/dang-ky",
        "/api/",
        "/media/news/",
    ):
        assert forbidden_prefix in source, (
            f"sw.js must explicitly bypass private path: {forbidden_prefix}"
        )
    assert 'request.method !== "GET"' in source


def test_offline_fallback_page_renders_bilingual_and_saved_batches_hooks(
    client: TestClient,
) -> None:
    vi_resp = client.get("/offline")
    assert vi_resp.status_code == 200
    vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
    assert "cookie" in vary_values
    vi_html = vi_resp.text
    assert "<title>Đang ngoại tuyến | vCraft Bát Tràng</title>" in vi_html
    assert "data-offline-page" in vi_html
    assert "data-offline-retry" in vi_html
    assert "data-cached-batches-list" in vi_html
    assert "data-cached-batches-empty" in vi_html
    assert "/static/js/pwa_offline.js" in vi_html
    assert "Thử lại" in vi_html

    client.cookies.set(LANG_COOKIE_NAME, "en")
    en_resp = client.get("/offline")
    assert en_resp.status_code == 200
    en_html = en_resp.text
    assert "<title>Offline | vCraft Bát Tràng</title>" in en_html
    assert "Try again" in en_html
    assert "data-cached-batches-list" in en_html


def test_document_head_declares_manifest_and_layout_registers_sw(
    client: TestClient,
) -> None:
    for path in ("/", "/offline"):
        resp = client.get(path)
        assert resp.status_code == 200
        assert '<link rel="manifest" href="/manifest.webmanifest">' in resp.text
        assert '<meta name="theme-color" content="#1E4E79">' in resp.text
        assert '<link rel="apple-touch-icon" href="/static/img/icon-192.png">' in resp.text

    layout_js = (PROJECT_ROOT / "app" / "static" / "js" / "layout.js").read_text(encoding="utf-8")
    assert '"serviceWorker" in navigator' in layout_js
    assert 'navigator.serviceWorker.register("/sw.js"' in layout_js


def test_batch_traceability_page_exposes_offline_banner_and_recent_cache_hooks(
    make_client: ClientFactory,
    migrated_test_db: str,
) -> None:
    suffix = uuid.uuid4().hex[:6].upper()
    batch_code = f"BT-PWA-{suffix}"
    owner_email = f"pwa-{suffix.lower()}@example.com"
    workshop_slug = f"xuong-pwa-{suffix.lower()}"

    engine = create_engine(migrated_test_db)
    try:
        with Session(engine) as db:
            owner = User(
                id=uuid.uuid4(),
                email=owner_email,
                password_hash=Argon2PasswordHasher().hash("ValidPassword1"),
                full_name="Nghệ nhân PWA",
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add(owner)
            db.flush()

            workshop = Workshop(
                id=uuid.uuid4(),
                owner_user_id=owner.id,
                slug=workshop_slug,
                name_vi="Xưởng Gốm Ngoại Tuyến",
                name_en="Offline Pottery Studio",
                artisan_name=owner.full_name,
                phone="0912345678",
                address_vi="Xã Bát Tràng, Thành phố Hà Nội",
                address_en="Bát Tràng Commune, Hanoi",
                history_vi="Câu chuyện chế tác gốm Bát Tràng.",
                opening_hours="08:00 - 17:30",
                is_verified=True,
                is_active=True,
            )
            db.add(workshop)
            db.flush()

            batch = ProductionBatch(
                id=uuid.uuid4(),
                workshop_id=workshop.id,
                batch_code=batch_code,
                batch_type=BatchType.EXHIBITION.value,
                title_vi="Lô ấm men rạn cổ",
                title_en="Crackled Glaze Teapot Batch",
                quantity=20,
                completed_quantity=20,
                status=BatchStatus.COMPLETED.value,
                completed_at=date(2026, 12, 1),
            )
            db.add(batch)
            db.commit()
    finally:
        engine.dispose()

    with make_client() as anon:
        vi_resp = anon.get(f"/lo-gom/{batch_code}")
        assert vi_resp.status_code == 200
        vi_html = vi_resp.text
        assert f'data-batch-code="{batch_code}"' in vi_html
        assert 'data-batch-title="Lô ấm men rạn cổ"' in vi_html
        assert 'data-workshop-name="Xưởng Gốm Ngoại Tuyến"' in vi_html
        assert "data-offline-banner" in vi_html
        assert "data-offline-reload" in vi_html
        assert "Chứng thực nguồn gốc" not in vi_html.replace("\xa0", " ")
        assert "nhật ký còn được cập nhật" in vi_html.replace("\xa0", " ")
        assert "Bản lưu ngoại\u00a0tuyến" in vi_html
        assert "/static/js/pwa_offline.js" in vi_html

        anon.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = anon.get(f"/lo-gom/{batch_code}")
        assert en_resp.status_code == 200
        assert "Offline copy" in en_resp.text
        assert "data-save-offline" in en_resp.text and "Save offline" in en_resp.text
        assert anon.post(
            "/api/auth/login", json={"email": owner_email, "password": "ValidPassword1"}
        ).is_success
        path = f"/lo-gom/{batch_code}"
        personal = anon.get(path)
        assert "private" in personal.headers["cache-control"]
        assert owner_email in personal.text
        public = anon.get(path, headers={"X-Vcraft-Offline": "1"})
        assert "Offline Pottery Studio" in public.text and owner_email not in public.text
        assert "private" not in public.headers.get("cache-control", "")
        assert '<meta name="csrf-token" content="">' in public.text
