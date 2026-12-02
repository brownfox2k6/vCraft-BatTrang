"""Reader access through public URLs, artisan workspace and original WebP URLs."""

from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.models.auth import UserRole
from tests.conftest import ClientFactory
from tests.test_admin_news import _news_image, _seed_user
from tests.test_artisan_products import _login, _seed_artisan


@pytest.fixture
def readers(
    make_client: ClientFactory, clean_auth_db: str, tmp_path: Path
) -> Iterator[dict[str, TestClient]]:
    roles = ("guest", "admin", "buyer", "verified", "unverified", "locked")
    with ExitStack() as stack:
        clients = {
            role: stack.enter_context(make_client(media_root=str(tmp_path))) for role in roles
        }
        for role in roles[1:]:
            email = f"{role}@battrang.vn"
            if role in {"admin", "buyer"}:
                _seed_user(
                    clean_auth_db,
                    email=email,
                    full_name=role,
                    role=UserRole(role),
                    password="ValidPassword1",
                )
            else:
                _seed_artisan(
                    clean_auth_db,
                    email=email,
                    slug=role,
                    name_vi=role,
                    is_verified=role != "unverified",
                    is_active=role != "locked",
                )
            _login(clients[role], email=email)
        yield clients


def post(admin: TestClient, title: str, visibility: str, **fields: object) -> dict[str, str]:
    result = admin.post(
        "/api/admin/news",
        json=dict(
            title_vi=title, content_vi=f"Body {title}", category="event", visibility=visibility
        )
        | fields,
    )
    assert result.status_code == 201, result.text
    return dict(result.json()["data"])


def test_news_cover_permissions_follow_current_posts_at_original_urls(
    readers: dict[str, TestClient],
) -> None:
    admin = readers["admin"]
    upload = admin.post(
        "/api/media/upload",
        data={"category": "news"},
        files={"files": ("cover.png", _news_image(), "image/png")},
    )
    assert upload.status_code == 201
    asset = upload.json()["data"][0]
    urls = [asset[key] for key in ("thumb_url", "medium_url", "large_url")]

    def check(allowed: set[str]) -> None:
        for url in urls:
            for role, client in readers.items():
                response = client.get(url)
                assert response.status_code == (200 if role in allowed else 404), (url, role)
                assert "no-store" in response.headers["cache-control"]
                if role in allowed:
                    assert response.headers["content-type"] == "image/webp"

    check({"admin"})
    internal = post(admin, "Kiln", "internal", cover_media_id=asset["id"])
    check({"admin", "verified"})
    shared = post(admin, "Festival", "public", cover_media_id=asset["id"])
    check(set(readers))
    assert (
        admin.patch("/api/admin/news/" + shared["id"], json={"visibility": "internal"}).status_code
        == 200
    )
    check({"admin", "verified"})
    assert admin.delete("/api/admin/news/" + shared["id"]).status_code == 204
    assert (
        admin.patch("/api/admin/news/" + internal["id"], json={"cover_media_id": None}).status_code
        == 200
    )
    check({"admin"})


def test_reader_routes_enforce_scope_and_pagination(readers: dict[str, TestClient]) -> None:
    admin = readers["admin"]
    public = post(admin, "Open kiln", "public", is_pinned=True)
    private = post(admin, "Internal kiln", "internal", is_pinned=True)
    post(admin, "Clay supply", "public", category="material_price")
    for role, client in readers.items():
        result = client.get("/api/news?page_size=1")
        assert result.status_code == 200
        assert result.json()["meta"]["total"] == 2
        assert [item["slug"] for item in result.json()["data"]] == [public["slug"]]
        assert (
            client.get("/api/news?category=material_price").json()["data"][0]["title"]
            == "Clay supply"
        )
        listing = client.get("/tin-lang-nghe")
        assert listing.status_code == 200 and "Open kiln" in listing.text
        assert "Internal kiln" not in listing.text
        assert "Body Open kiln" in client.get("/tin-lang-nghe/" + public["slug"]).text
        missing = client.get("/tin-lang-nghe/" + private["slug"])
        assert missing.status_code == 404 and "Internal kiln" not in missing.text
        for url in (
            "/nghe-nhan/tin-tuc",
            "/nghe-nhan/tin-tuc/" + private["slug"],
            "/nghe-nhan/tin-tuc/" + public["slug"],
            "/api/artisan/news",
        ):
            resp = client.get(url, follow_redirects=False)
            if role == "verified":
                assert resp.status_code == 200
                assert (
                    "Open kiln" if url.endswith(public["slug"]) else "Internal kiln"
                ) in resp.text
            elif role == "guest":
                assert resp.status_code == (401 if url.startswith("/api") else 303)
            else:
                assert resp.status_code == 403 and "Internal kiln" not in resp.text
    assert (
        admin.patch("/api/admin/news/" + public["id"], json={"visibility": "internal"}).status_code
        == 200
    )
    assert readers["guest"].get("/tin-lang-nghe/" + public["slug"]).status_code == 404
