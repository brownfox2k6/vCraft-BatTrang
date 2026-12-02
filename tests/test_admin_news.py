"""Integration tests for Admin community news management (Issue #15)."""

import io
import uuid
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.i18n.formatting import format_datetime
from app.models.auth import User, UserRole
from tests.conftest import ClientFactory


def _seed_user(
    db_url: str,
    *,
    email: str,
    full_name: str,
    role: UserRole,
    password: str,
) -> uuid.UUID:
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            user = User(
                email=email,
                full_name=full_name,
                password_hash=Argon2PasswordHasher().hash(password),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.commit()
            return user.id
    finally:
        engine.dispose()


def _login(client, *, email: str, password: str) -> None:  # type: ignore[no-untyped-def]
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text


def _news_image() -> bytes:
    image = Image.new("RGB", (32, 32), color=(40, 80, 120))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_admin_news_page_and_api_require_admin(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    for role, email, password in (
        (UserRole.ADMIN, "news-admin@battrang.vn", "AdminPassword1"),
        (UserRole.BUYER, "news-buyer@battrang.vn", "BuyerPassword1"),
        (UserRole.ARTISAN, "news-artisan@battrang.vn", "ArtisanPassword1"),
    ):
        _seed_user(
            clean_auth_db,
            email=email,
            full_name=f"{role.value} news user",
            role=role,
            password=password,
        )

    with make_client() as anon:
        page = anon.get("/quan-tri/tin-cong-dong", follow_redirects=False)
        assert page.status_code == 303
        listing = anon.get("/api/admin/news")
        assert listing.status_code == 401
        assert anon.post("/api/admin/news", json={}).status_code == 401
        assert anon.patch(f"/api/admin/news/{uuid.uuid4()}", json={}).status_code == 401
        assert anon.delete(f"/api/admin/news/{uuid.uuid4()}").status_code == 401

    for _role, email, password in (
        (UserRole.BUYER, "news-buyer@battrang.vn", "BuyerPassword1"),
        (UserRole.ARTISAN, "news-artisan@battrang.vn", "ArtisanPassword1"),
    ):
        with make_client() as client:
            _login(client, email=email, password=password)
            assert client.get("/quan-tri/tin-cong-dong").status_code == 403
            assert client.get("/api/admin/news").status_code == 403
            assert client.post("/api/admin/news", json={}).status_code == 403
            assert client.patch(f"/api/admin/news/{uuid.uuid4()}", json={}).status_code == 403
            assert client.delete(f"/api/admin/news/{uuid.uuid4()}").status_code == 403

    with make_client() as admin:
        _login(admin, email="news-admin@battrang.vn", password="AdminPassword1")
        page = admin.get("/quan-tri/tin-cong-dong")
        assert page.status_code == 200
        assert "Cookie" in page.headers.get("vary", "")
        assert 'href="/quan-tri/tin-cong-dong"' in page.text
        assert 'name="title_vi"' in page.text
        assert 'name="content_vi"' in page.text
        assert 'data-category="news"' in page.text
        assert "admin_news.js" in page.text
        assert admin.get("/api/admin/news").status_code == 200

        admin.cookies.set(LANG_COOKIE_NAME, "en")
        english_page = admin.get("/quan-tri/tin-cong-dong")
        assert "<title>Community News |" in english_page.text
        assert "Community News Management" in english_page.text


def test_news_media_upload_is_admin_only(
    make_client: ClientFactory,
    clean_auth_db: str,
    tmp_path: Path,
) -> None:
    for role, email, password in (
        (UserRole.ADMIN, "news-upload-admin@battrang.vn", "AdminPassword1"),
        (UserRole.BUYER, "news-upload-buyer@battrang.vn", "BuyerPassword1"),
        (UserRole.ARTISAN, "news-upload-artisan@battrang.vn", "ArtisanPassword1"),
    ):
        _seed_user(
            clean_auth_db,
            email=email,
            full_name=f"{role.value} news uploader",
            role=role,
            password=password,
        )

    for _role, email, password in (
        (UserRole.BUYER, "news-upload-buyer@battrang.vn", "BuyerPassword1"),
        (UserRole.ARTISAN, "news-upload-artisan@battrang.vn", "ArtisanPassword1"),
    ):
        with make_client(media_root=str(tmp_path)) as client:
            _login(client, email=email, password=password)
            response = client.post(
                "/api/media/upload",
                data={"category": "news"},
                files=[("files", ("cover.png", _news_image(), "image/png"))],
            )
            assert response.status_code == 403

    with make_client(media_root=str(tmp_path)) as admin:
        _login(admin, email="news-upload-admin@battrang.vn", password="AdminPassword1")
        response = admin.post(
            "/api/media/upload",
            data={"category": "news"},
            files=[("files", ("cover.png", _news_image(), "image/png"))],
        )
        assert response.status_code == 201
        assert response.json()["data"][0]["category"] == "news"


def test_admin_can_create_news_with_unique_slug_publish_time_and_audit(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="news-create-admin@battrang.vn",
        full_name="News Admin",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    with make_client() as admin:
        _login(admin, email="news-create-admin@battrang.vn", password="AdminPassword1")
        payload = {
            "title_vi": "Lịch cắt điện Bát Tràng",
            "title_en": "Bat Trang power schedule",
            "summary_vi": "Lịch bảo trì điện trong tuần.",
            "summary_en": "This week's power maintenance schedule.",
            "content_vi": "Thông tin lịch cắt điện.",
            "content_en": "Power maintenance details.",
            "category": "power_schedule",
            "visibility": "internal",
        }
        before_create = datetime.now(UTC)
        first = admin.post("/api/admin/news", json=payload)
        after_create = datetime.now(UTC)
        assert first.status_code == 201, first.text
        first_post = first.json()["data"]
        assert first_post["slug"] == "lich-cat-dien-bat-trang"
        assert first_post["visibility"] == "internal"
        published_at = datetime.fromisoformat(first_post["published_at"])
        assert before_create <= published_at <= after_create
        assert first_post["published_at_display"] == format_datetime(published_at, "vi")

        duplicate = admin.post("/api/admin/news", json=payload)
        assert duplicate.status_code == 201, duplicate.text
        assert duplicate.json()["data"]["slug"] == "lich-cat-dien-bat-trang-2"

        audit = admin.get("/api/admin/audit-logs?action=news.created")
        assert audit.status_code == 200
        rows = audit.json()["data"]
        assert len(rows) == 2
        assert {row["target_id"] for row in rows} == {
            first_post["id"],
            duplicate.json()["data"]["id"],
        }


def test_admin_news_searches_only_four_bilingual_title_and_summary_fields(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="news-search-admin@battrang.vn",
        full_name="News Search Admin",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    with make_client() as admin:
        _login(admin, email="news-search-admin@battrang.vn", password="AdminPassword1")
        records: list[dict[str, str | bool]] = [
            {
                "title_vi": "Needle title VI",
                "content_vi": "News content.",
                "category": "material_price",
                "visibility": "public",
            },
            {
                "title_vi": "Power update",
                "title_en": "Needle title EN",
                "content_vi": "News content.",
                "category": "power_schedule",
                "visibility": "public",
            },
            {
                "title_vi": "Policy update",
                "summary_vi": "Needle summary VI",
                "content_vi": "News content.",
                "category": "policy",
                "visibility": "internal",
            },
            {
                "title_vi": "Village event",
                "summary_en": "Needle summary EN",
                "content_vi": "News content.",
                "category": "event",
                "visibility": "internal",
                "is_pinned": True,
            },
            {
                "title_vi": "Unmatched title",
                "content_vi": "Needle only in long content",
                "category": "event",
                "visibility": "public",
            },
        ]
        created_ids: list[str] = []
        for record in records:
            response = admin.post(
                "/api/admin/news",
                json=record,
            )
            assert response.status_code == 201, response.text
            created_ids.append(response.json()["data"]["id"])

        results = admin.get("/api/admin/news?q=Needle")
        assert results.status_code == 200
        items = results.json()["data"]
        assert {item["id"] for item in items} == set(created_ids[:4])
        assert items[0]["id"] == created_ids[3]
        filtered = admin.get("/api/admin/news?category=policy&visibility=internal")
        assert [item["id"] for item in filtered.json()["data"]] == [created_ids[2]]


def test_admin_news_api_rejects_invalid_create_and_update_fields(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="news-validation-admin@battrang.vn",
        full_name="News Validation Admin",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    with make_client() as admin:
        _login(admin, email="news-validation-admin@battrang.vn", password="AdminPassword1")
        invalid = admin.post("/api/admin/news", json={})
        assert invalid.status_code == 422
        assert set(invalid.json()["meta"]["field_errors"]) == {
            "title_vi",
            "content_vi",
            "category",
            "visibility",
        }

        created = admin.post(
            "/api/admin/news",
            json={
                "title_vi": "Bản tin hợp lệ",
                "content_vi": "Nội dung.",
                "category": "policy",
                "visibility": "public",
            },
        )
        assert created.status_code == 201
        post_id = created.json()["data"]["id"]
        invalid_update = admin.patch(
            f"/api/admin/news/{post_id}",
            json={"title_vi": " ", "category": "unknown", "visibility": "staff"},
        )
        assert invalid_update.status_code == 422
        assert set(invalid_update.json()["meta"]["field_errors"]) == {
            "title_vi",
            "category",
            "visibility",
        }


def test_admin_news_ssr_escapes_user_supplied_content(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="news-xss-admin@battrang.vn",
        full_name="News XSS Admin",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    with make_client() as admin:
        _login(admin, email="news-xss-admin@battrang.vn", password="AdminPassword1")
        response = admin.post(
            "/api/admin/news",
            json={
                "title_vi": '<img src=x onerror="alert(1)">',
                "summary_vi": '<script>alert("xss")</script>',
                "content_vi": "Plain text body.",
                "category": "event",
                "visibility": "public",
            },
        )
        assert response.status_code == 201
        page = admin.get("/quan-tri/tin-cong-dong")
        assert "&lt;img src=x onerror=&#34;alert(1)&#34;&gt;" in page.text
        assert '<script>alert("xss")</script>' not in page.text


def test_admin_can_update_remove_cover_and_delete_news_with_audit(
    make_client: ClientFactory,
    clean_auth_db: str,
    tmp_path: Path,
) -> None:
    _seed_user(
        clean_auth_db,
        email="news-edit-admin@battrang.vn",
        full_name="News Editor",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    with make_client(media_root=str(tmp_path)) as admin:
        _login(admin, email="news-edit-admin@battrang.vn", password="AdminPassword1")
        media_response = admin.post(
            "/api/media/upload",
            data={"category": "news"},
            files=[
                ("files", ("cover-one.png", _news_image(), "image/png")),
                ("files", ("cover-two.png", _news_image(), "image/png")),
            ],
        )
        assert media_response.status_code == 201
        cover_ids = [item["id"] for item in media_response.json()["data"]]
        created = admin.post(
            "/api/admin/news",
            json={
                "title_vi": "Sự kiện gốm Bát Tràng",
                "content_vi": "Ngày hội gốm truyền thống.",
                "category": "event",
                "visibility": "public",
                "cover_media_id": cover_ids[0],
            },
        )
        assert created.status_code == 201, created.text
        original = created.json()["data"]

        updated = admin.patch(
            f"/api/admin/news/{original['id']}",
            json={
                "title_vi": "Ngày hội gốm Bát Tràng",
                "content_vi": "Ngày hội gốm truyền thống diễn ra cuối tuần.",
                "category": "policy",
                "visibility": "internal",
                "is_pinned": True,
                "cover_media_id": cover_ids[1],
            },
        )
        assert updated.status_code == 200, updated.text
        updated_post = updated.json()["data"]
        assert updated_post["slug"] == original["slug"]
        assert updated_post["published_at"] == original["published_at"]
        assert updated_post["title_vi"] == "Ngày hội gốm Bát Tràng"
        assert updated_post["category"] == "policy"
        assert updated_post["visibility"] == "internal"
        assert updated_post["is_pinned"] is True
        assert updated_post["cover_media_id"] == cover_ids[1]

        cleared = admin.patch(f"/api/admin/news/{original['id']}", json={"cover_media_id": None})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["data"]["cover_media_id"] is None
        assert cleared.json()["data"]["published_at"] == original["published_at"]

        deleted = admin.delete(f"/api/admin/news/{original['id']}")
        assert deleted.status_code == 204
        assert admin.get("/api/admin/news").json()["data"] == []
        for action in ("news.updated", "news.deleted"):
            audit = admin.get(f"/api/admin/audit-logs?action={action}")
            assert audit.status_code == 200
            assert {row["target_id"] for row in audit.json()["data"]} == {original["id"]}
