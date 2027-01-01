"""Integration tests for the Bát Tràng interactive village map (/ban-do & /api/workshops/map)."""

import json
import unicodedata
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.main import create_app
from app.models.auth import User, UserRole
from app.models.media import MediaAsset
from app.models.workshop import Workshop
from app.routers.dependencies import get_db
from tests.conftest import ClientFactory


def test_geojson_boundary_landmarks_and_self_hosted_leaflet_assets_are_served(
    client: TestClient,
) -> None:
    geojson_resp = client.get("/static/data/battrang_boundary.geojson")
    assert geojson_resp.status_code == 200
    raw_text = geojson_resp.text
    assert "Gia Lâm" not in raw_text
    assert "Thôn Bát Tràng" not in raw_text

    payload = json.loads(raw_text)
    assert payload["type"] == "FeatureCollection"
    features = payload["features"]
    polygons = [f for f in features if f["geometry"]["type"] == "Polygon"]
    points = [f for f in features if f["geometry"]["type"] == "Point"]

    assert len(polygons) == 2
    by_kind = {p["properties"]["feature_kind"]: p for p in polygons}
    assert set(by_kind) == {"boundary", "historic_core"}
    commune = by_kind["boundary"]
    core = by_kind["historic_core"]
    assert "Xã Bát Tràng" in commune["properties"]["name_vi"]
    assert "Bát Tràng Commune" in commune["properties"]["name_en"]
    assert "Làng gốm cổ" in core["properties"]["name_vi"]
    assert len(commune["geometry"]["coordinates"][0]) >= 30
    assert commune["geometry"]["coordinates"][0][0] == commune["geometry"]["coordinates"][0][-1]
    assert len(core["geometry"]["coordinates"][0]) >= 8
    assert core["geometry"]["coordinates"][0][0] == core["geometry"]["coordinates"][0][-1]

    assert len(points) >= 5
    vi_names = {p["properties"]["name_vi"] for p in points}
    for required_landmark in (
        "Chợ gốm Bát Tràng",
        "Đình làng Bát Tràng",
        "Nhà văn hóa làng nghề",
        "Bảo tàng Gốm Bát Tràng",
        "Bến thuyền Sông Hồng",
    ):
        assert required_landmark in vi_names
    for point in points:
        assert point["properties"]["name_en"]
        assert point["properties"]["landmark_type"]
        lng, lat = point["geometry"]["coordinates"]
        assert 105.89 <= lng <= 105.94
        assert 20.96 <= lat <= 21.00

    css_resp = client.get("/static/vendor/leaflet/leaflet.css")
    js_resp = client.get("/static/vendor/leaflet/leaflet.js")
    assert css_resp.status_code == 200
    assert "leaflet-container" in css_resp.text
    assert js_resp.status_code == 200
    assert len(js_resp.text) > 10_000


def _sqlite_fold_vietnamese(value: str | None) -> str | None:
    if value is None:
        return None
    nfd = unicodedata.normalize("NFD", value)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return stripped.replace("Đ", "d").replace("đ", "d").lower()


def _create_map_test_client() -> tuple[TestClient, sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_fold_fn(dbapi_conn: Any, _conn_record: Any) -> None:
        dbapi_conn.create_function("fold_vietnamese", 1, _sqlite_fold_vietnamese)

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    app = create_app()

    def _override_get_db() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app), session_factory


def _seed_map_workshops(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as db:
        users = [
            User(
                email=f"artisan{idx}@vcraft.test",
                full_name=f"Artisan {idx}",
                password_hash="hashed-pass",
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            for idx in range(1, 6)
        ]
        db.add_all(users)
        db.flush()

        cover = MediaAsset(
            owner_user_id=users[0].id,
            original_filename="an-gom.jpg",
            mime_type="image/webp",
            size_bytes=12345,
            width=1200,
            height=900,
            thumb_path="2026/11/an-gom_thumb.webp",
            medium_path="2026/11/an-gom_medium.webp",
            large_path="2026/11/an-gom_large.webp",
        )
        db.add(cover)
        db.flush()

        db.add_all(
            [
                Workshop(
                    owner_user_id=users[0].id,
                    slug="xuong-an-gom",
                    name_vi="Xưởng An Gốm",
                    name_en="An Ceramic Workshop",
                    tagline_vi="Gìn giữ hồn đất",
                    tagline_en="Preserving clay heritage",
                    artisan_name="Nghệ nhân Nguyễn Văn An",
                    phone="0912000001",
                    address_vi="Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
                    address_en="Hamlet 3, Bát Tràng Commune, Hanoi",
                    history_vi="Bốn đời giữ nghề.",
                    opening_hours="08:30 - 17:30",
                    is_open_now=True,
                    has_experience=True,
                    experience_desc_vi="Trải nghiệm vuốt gốm trên bàn xoay",
                    experience_desc_en="Hands-on pottery wheel throwing",
                    latitude=Decimal("20.977200"),
                    longitude=Decimal("105.914500"),
                    cover_media_id=cover.id,
                    is_verified=True,
                    is_active=True,
                ),
                Workshop(
                    owner_user_id=users[1].id,
                    slug="gom-moc",
                    name_vi="Gốm Mộc",
                    name_en=None,
                    tagline_vi="Đề cao vẻ đẹp thuần khiết",
                    artisan_name="Nghệ nhân Trần Văn Mộc",
                    phone="0912000002",
                    address_vi="Xóm 1, Xã Bát Tràng, Thành phố Hà Nội",
                    history_vi="Gốm mộc truyền thống.",
                    opening_hours="09:00 - 17:00",
                    is_open_now=False,
                    has_experience=False,
                    latitude=Decimal("20.976500"),
                    longitude=Decimal("105.913200"),
                    is_verified=True,
                    is_active=True,
                ),
                Workshop(
                    owner_user_id=users[2].id,
                    slug="xuong-thieu-toa-do",
                    name_vi="Xưởng Thiếu Tọa Độ",
                    artisan_name="Nghệ nhân C",
                    phone="0912000003",
                    address_vi="Xã Bát Tràng, Thành phố Hà Nội",
                    history_vi="Chưa cập nhật tọa độ.",
                    opening_hours="08:00 - 17:00",
                    is_open_now=True,
                    has_experience=True,
                    latitude=None,
                    longitude=None,
                    is_verified=True,
                    is_active=True,
                ),
                Workshop(
                    owner_user_id=users[3].id,
                    slug="xuong-bi-khoa",
                    name_vi="Xưởng Bị Khóa",
                    artisan_name="Nghệ nhân D",
                    phone="0912000004",
                    address_vi="Xã Bát Tràng, Thành phố Hà Nội",
                    history_vi="Tạm khóa.",
                    opening_hours="08:00 - 17:00",
                    is_open_now=True,
                    has_experience=True,
                    latitude=Decimal("20.978000"),
                    longitude=Decimal("105.915000"),
                    is_verified=True,
                    is_active=False,
                ),
                Workshop(
                    owner_user_id=users[4].id,
                    slug="xuong-chua-duyet",
                    name_vi="Xưởng Chưa Duyệt",
                    artisan_name="Nghệ nhân E",
                    phone="0912000005",
                    address_vi="Xã Bát Tràng, Thành phố Hà Nội",
                    history_vi="Chờ duyệt.",
                    opening_hours="08:00 - 17:00",
                    is_open_now=True,
                    has_experience=True,
                    latitude=Decimal("20.978200"),
                    longitude=Decimal("105.915200"),
                    is_verified=False,
                    is_active=True,
                ),
            ]
        )
        db.commit()


def test_map_api_returns_only_verified_active_located_workshops_with_filters_and_i18n() -> None:
    map_client, session_factory = _create_map_test_client()
    _seed_map_workshops(session_factory)

    resp = map_client.get("/api/workshops/map")
    assert resp.status_code == 200
    body = resp.json()
    assert body["error"] is None
    data = body["data"]
    assert data["center"] == [pytest.approx(20.9772), pytest.approx(105.9145)]
    assert data["zoom"] == 16

    workshops = data["workshops"]
    slugs = [w["slug"] for w in workshops]
    assert set(slugs) == {"xuong-an-gom", "gom-moc"}

    by_slug = {w["slug"]: w for w in workshops}
    an = by_slug["xuong-an-gom"]
    assert an["id"]
    assert an["name"] == "Xưởng An Gốm"
    assert an["artisan_name"] == "Nghệ nhân Nguyễn Văn An"
    assert an["opening_hours"] == "08:30 - 17:30"
    assert an["is_open_now"] is True
    assert an["has_experience"] is True
    assert an["experience_desc"] == "Trải nghiệm vuốt gốm trên bàn xoay"
    assert an["latitude"] == pytest.approx(20.9772)
    assert an["longitude"] == pytest.approx(105.9145)
    assert an["thumb_url"] == "/media/2026/11/an-gom_thumb.webp"
    assert an["medium_url"] == "/media/2026/11/an-gom_medium.webp"
    assert an["profile_url"] == "/xuong/xuong-an-gom"
    assert "phone" not in an
    assert "owner_user_id" not in an

    # Filter checks (for #13 readiness)
    assert [
        w["slug"]
        for w in map_client.get("/api/workshops/map?open_now=true").json()["data"]["workshops"]
    ] == ["xuong-an-gom"]
    assert [
        w["slug"]
        for w in map_client.get("/api/workshops/map?has_experience=false").json()["data"][
            "workshops"
        ]
    ] == ["gom-moc"]
    assert [
        w["slug"] for w in map_client.get("/api/workshops/map?q=Mộc").json()["data"]["workshops"]
    ] == ["gom-moc"]

    # English localization + fallback to Vietnamese
    map_client.cookies.set(LANG_COOKIE_NAME, "en")
    en_workshops = {
        w["slug"]: w for w in map_client.get("/api/workshops/map").json()["data"]["workshops"]
    }
    assert en_workshops["xuong-an-gom"]["name"] == "An Ceramic Workshop"
    assert en_workshops["xuong-an-gom"]["experience_desc"] == "Hands-on pottery wheel throwing"
    assert en_workshops["gom-moc"]["name"] == "Gốm Mộc"


def test_village_map_ssr_page_renders_bilingually_with_leaflet_and_focus_slug() -> None:
    map_client, session_factory = _create_map_test_client()
    _seed_map_workshops(session_factory)

    vi_resp = map_client.get("/ban-do?workshop=xuong-an-gom")
    assert vi_resp.status_code == 200
    assert vi_resp.headers["content-type"].startswith("text/html")
    vary_values = [v.strip().lower() for v in vi_resp.headers.get("vary", "").split(",") if v]
    assert "cookie" in vary_values

    vi_html = vi_resp.text
    vi_plain = vi_html.replace("\u00a0", " ")
    assert "Bản đồ làng nghề | vCraft Bát Tràng" in vi_plain
    assert "Một ngày ở Bát Tràng" in vi_plain
    assert 'data-map-view="commune"' in vi_html
    assert 'data-map-view="village"' in vi_html
    assert "Xã Bát Tràng" in vi_plain
    assert "Gia Lâm" not in vi_plain
    assert "/static/vendor/leaflet/leaflet.css" in vi_html
    assert "/static/vendor/leaflet/leaflet.js" in vi_html
    assert "/static/js/village_map.js" in vi_html
    assert "/static/data/battrang_boundary.geojson" in vi_html
    assert 'data-focus-workshop="xuong-an-gom"' in vi_html
    assert "Xưởng An Gốm" in vi_plain
    assert "Gốm Mộc" in vi_plain
    assert "Xưởng Bị Khóa" not in vi_plain
    assert "Xưởng Chưa Duyệt" not in vi_plain
    assert "Xưởng Thiếu Tọa Độ" not in vi_plain

    map_client.cookies.set(LANG_COOKIE_NAME, "en")
    en_resp = map_client.get("/ban-do")
    assert en_resp.status_code == 200
    en_plain = en_resp.text.replace("\u00a0", " ")
    assert "Village Map | vCraft Bát Tràng" in en_plain
    assert "A Day in Bát Tràng" in en_plain
    assert "Bát Tràng Commune" in en_plain
    assert "An Ceramic Workshop" in en_plain


def test_compiled_stylesheet_styles_leaflet_popups_controls_and_dark_tiles(
    client: TestClient,
) -> None:
    response = client.get("/static/css/app.css")
    assert response.status_code == 200
    css = response.text.lower()

    for selector in (
        ".leaflet-popup-content-wrapper",
        ".leaflet-popup-tip",
        ".leaflet-bar",
        ".vcraft-popup-card",
        ".vcraft-landmark-pill",
        ".leaflet-tile-pane",
    ):
        assert selector in css


def test_map_api_supports_combined_and_filters_and_returns_filter_metadata() -> None:
    map_client, session_factory = _create_map_test_client()
    _seed_map_workshops(session_factory)

    all_body = map_client.get("/api/workshops/map").json()
    assert all_body["meta"] == {
        "total": 2,
        "filters": {"q": None, "open_now": None, "has_experience": None},
    }

    combined = map_client.get(
        "/api/workshops/map?q=bàn xoay&open_now=true&has_experience=true"
    ).json()
    assert [w["slug"] for w in combined["data"]["workshops"]] == ["xuong-an-gom"]
    assert combined["meta"] == {
        "total": 1,
        "filters": {"q": "bàn xoay", "open_now": True, "has_experience": True},
    }

    contradicting = map_client.get("/api/workshops/map?q=Mộc&open_now=true").json()
    assert contradicting["data"]["workshops"] == []
    assert contradicting["meta"] == {
        "total": 0,
        "filters": {"q": "Mộc", "open_now": True, "has_experience": None},
    }

    # Matches English name and artisan name, while excluding locked/unverified workshops.
    by_en = map_client.get("/api/workshops/map?q=Ceramic&has_experience=true").json()
    assert [w["slug"] for w in by_en["data"]["workshops"]] == ["xuong-an-gom"]

    by_artisan = map_client.get("/api/workshops/map?q=Trần Văn Mộc").json()
    assert [w["slug"] for w in by_artisan["data"]["workshops"]] == ["gom-moc"]

    locked_search = map_client.get("/api/workshops/map?q=Bị Khóa").json()
    assert locked_search["data"]["workshops"] == []

    invalid_bool = map_client.get("/api/workshops/map?open_now=notabool")
    assert invalid_bool.status_code == 422


def test_village_map_ssr_renders_filter_bar_initial_query_state_and_empty_state() -> None:
    map_client, session_factory = _create_map_test_client()
    _seed_map_workshops(session_factory)

    default_resp = map_client.get("/ban-do")
    assert default_resp.status_code == 200
    html = default_resp.text
    assert "data-map-search" in html
    assert 'data-map-switch="open_now"' in html
    assert 'data-map-switch="has_experience"' in html
    assert 'role="switch"' in html
    assert "data-map-reset" in html

    filtered_resp = map_client.get("/ban-do?q=An&open_now=true&has_experience=true")
    assert filtered_resp.status_code == 200
    f_html = filtered_resp.text
    f_plain = f_html.replace("\u00a0", " ")
    assert 'value="An"' in f_html
    assert 'aria-checked="true"' in f_html
    assert "Xưởng An Gốm" in f_plain
    assert "Gốm Mộc" not in f_plain

    empty_vi = map_client.get("/ban-do?q=KhongTonTai")
    assert empty_vi.status_code == 200
    assert "Không tìm thấy xưởng phù hợp" in empty_vi.text.replace("\u00a0", " ")

    map_client.cookies.set(LANG_COOKIE_NAME, "en")
    empty_en = map_client.get("/ban-do?q=KhongTonTai")
    assert empty_en.status_code == 200
    assert "No matching workshops found" in empty_en.text.replace("\u00a0", " ")


def test_map_filter_switch_styles_and_two_way_sync_script_are_bundled(
    client: TestClient,
) -> None:
    css_resp = client.get("/static/css/app.css")
    assert css_resp.status_code == 200
    css = css_resp.text.lower()
    for selector in (
        ".vcraft-map-switch",
        ".vcraft-map-switch-track",
        ".vcraft-map-switch-thumb",
        ".vcraft-map-switch-sage",
        ".vcraft-map-switch-terracotta",
    ):
        assert selector in css

    js_resp = client.get("/static/js/village_map.js")
    assert js_resp.status_code == 200
    js = js_resp.text
    for token in (
        "AbortController",
        "history.replaceState",
        "scrollIntoView",
        "data-map-search",
        "data-map-switch",
        "data-map-reset",
    ):
        assert token in js


def test_village_map_accent_insensitive_search_on_postgres(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    pw = Argon2PasswordHasher().hash("ValidPassword1")
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            owner1 = User(
                email="map-pg-1@battrang.vn",
                full_name="Nghệ nhân Đại Cát",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            owner2 = User(
                email="map-pg-2@battrang.vn",
                full_name="Trần Văn Mộc",
                password_hash=pw,
                role=UserRole.ARTISAN.value,
                is_active=True,
            )
            db.add_all([owner1, owner2])
            db.flush()
            db.add_all(
                [
                    Workshop(
                        owner_user_id=owner1.id,
                        slug="xuong-an-gom-pg",
                        name_vi="Xưởng An Gốm",
                        artisan_name="Nghệ nhân Đại Cát",
                        phone="0912111222",
                        address_vi="Xóm 1, Xã Bát Tràng, Thành phố Hà Nội",
                        history_vi="Truyền thống gốm Bát Tràng.",
                        opening_hours="08:00 - 17:30",
                        is_open_now=True,
                        has_experience=True,
                        experience_desc_vi="Trải nghiệm vuốt bàn xoay cùng nghệ nhân.",
                        latitude=Decimal("20.9765"),
                        longitude=Decimal("105.9135"),
                        is_verified=True,
                        is_active=True,
                    ),
                    Workshop(
                        owner_user_id=owner2.id,
                        slug="gom-moc-pg",
                        name_vi="Gốm Mộc",
                        artisan_name="Trần Văn Mộc",
                        phone="0912333444",
                        address_vi="Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
                        history_vi="Gốm mộc truyền thống.",
                        opening_hours="08:00 - 17:30",
                        is_open_now=False,
                        has_experience=False,
                        latitude=Decimal("20.9770"),
                        longitude=Decimal("105.9140"),
                        is_verified=True,
                        is_active=True,
                    ),
                ]
            )
            db.commit()
    finally:
        engine.dispose()

    with make_client() as client:
        for query in (
            "an gom",
            "DAI CAT",
            "ban xoay",
            unicodedata.normalize("NFD", "Xưởng An Gốm"),
        ):
            resp = client.get("/api/workshops/map", params={"q": query})
            assert resp.status_code == 200, query
            assert [w["slug"] for w in resp.json()["data"]["workshops"]] == ["xuong-an-gom-pg"]

        moc = client.get("/api/workshops/map", params={"q": "gom moc"})
        assert moc.status_code == 200
        assert [w["slug"] for w in moc.json()["data"]["workshops"]] == ["gom-moc-pg"]

        ssr = client.get("/ban-do", params={"q": "an gom"})
        assert ssr.status_code == 200
        assert "Xưởng An Gốm" in ssr.text.replace("\u00a0", " ")

        for wildcard in ("%", "_", "\\"):
            resp = client.get("/api/workshops/map", params={"q": wildcard})
            assert resp.status_code == 200, wildcard
            assert resp.json()["data"]["workshops"] == []
