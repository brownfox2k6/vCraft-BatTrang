"""Reader access through public URLs, artisan workspace and original WebP URLs."""

import re
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.i18n import LANG_COOKIE_NAME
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


def test_artisan_workspace_headers_show_section_or_article_title(
    readers: dict[str, TestClient],
) -> None:
    article = post(readers["admin"], "Lịch nung tháng này", "internal", title_en="Kiln schedule")
    artisan = readers["verified"]
    for lang, role, bids, news, title in (
        ("vi", "Nghệ nhân", "Yêu cầu báo giá", "Tin cộng đồng", "Lịch nung tháng này"),
        ("en", "Artisan", "Quote requests", "Community News", "Kiln schedule"),
    ):
        artisan.cookies.set(LANG_COOKIE_NAME, lang)
        for path, section in (
            ("/nghe-nhan/bao-gia", bids),
            ("/nghe-nhan/tin-tuc", news),
            ("/nghe-nhan/tin-tuc/" + article["slug"], title),
        ):
            html = artisan.get(path).text
            header = html.split("<header", 1)[1].split("</header>", 1)[0]
            assert f"{role} · {section}" in " ".join(header.split())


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


def test_public_news_uses_exhibition_layout_while_workspace_stays_isolated(
    readers: dict[str, TestClient],
) -> None:
    admin = readers["admin"]
    public = post(admin, "Open kiln", "public")
    internal = post(admin, "Internal outage", "internal", is_pinned=True)

    guest = readers["guest"]
    listing = guest.get("/tin-lang-nghe")
    assert listing.status_code == 200
    assert "no-store" in listing.headers["cache-control"]
    assert "max-w-6xl" not in listing.text
    assert "max-w-7xl" in listing.text
    assert "from-cream via-cream to-cream-deep/85" in listing.text

    pub_form_match = re.search(
        r'<form[^>]*action="/tin-lang-nghe"[^>]*>.*?</form>', listing.text, re.DOTALL
    )
    assert pub_form_match is not None
    pub_form = pub_form_match.group(0)
    assert "surface-card" in pub_form
    assert "form-label" in pub_form
    assert 'id="news-category"' in pub_form
    assert "form-input" in pub_form
    assert "btn-secondary" in pub_form

    pub_article = guest.get("/tin-lang-nghe/" + public["slug"])
    assert pub_article.status_code == 200
    assert "no-store" in pub_article.headers["cache-control"]
    assert "mx-auto max-w-3xl px-4 py-10 sm:px-6 lg:px-8" in pub_article.text

    verified = readers["verified"]
    ws_listing = verified.get("/nghe-nhan/tin-tuc")
    assert ws_listing.status_code == 200
    assert "no-store" in ws_listing.headers["cache-control"]
    assert "from-cream via-cream to-cream-deep/85" not in ws_listing.text
    assert "Internal outage" in ws_listing.text

    ws_form_match = re.search(
        r'<form[^>]*action="/nghe-nhan/tin-tuc"[^>]*>.*?</form>', ws_listing.text, re.DOTALL
    )
    assert ws_form_match is not None
    assert "surface-card" in ws_form_match.group(0)

    ws_article = verified.get("/nghe-nhan/tin-tuc/" + internal["slug"])
    assert ws_article.status_code == 200
    assert "no-store" in ws_article.headers["cache-control"]
    assert "mx-auto max-w-3xl px-4 py-10 sm:px-6 lg:px-8" not in ws_article.text


def _has_hidden_attr(tag: str) -> bool:
    return re.search(r"(?<!-)\bhidden\b(?!-)", tag) is not None


def test_news_cards_cover_wrapper_dimensions_empty_state_and_pagination(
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

    post(admin, "Festival with cover", "public", is_pinned=True, cover_media_id=asset["id"])
    post(admin, "Notice without cover", "public")
    post(
        admin,
        "Internal power outage",
        "internal",
        category="power_schedule",
        is_pinned=True,
    )

    guest = readers["guest"]
    page1 = guest.get("/tin-lang-nghe?page_size=1")
    assert page1.status_code == 200
    p1_items = re.search(r"<div data-items[^>]*>(.*?)</div>\s*<p data-empty", page1.text, re.DOTALL)
    assert p1_items is not None
    card1 = p1_items.group(1)
    assert "surface-card-interactive" in card1
    wrap1_match = re.search(r"<div data-cover-wrap[^>]*>", card1)
    assert wrap1_match is not None
    assert not _has_hidden_attr(wrap1_match.group(0))
    assert "aspect-[16/10]" in wrap1_match.group(0)
    assert 'width="1280"' in card1
    assert 'height="800"' in card1
    assert 'loading="lazy"' in card1
    assert 'decoding="async"' in card1

    empty1_match = re.search(r"<p data-empty[^>]*>", page1.text)
    assert empty1_match is not None
    assert "surface-card" in empty1_match.group(0)
    assert _has_hidden_attr(empty1_match.group(0))

    prev1_match = re.search(r'<a[^>]*data-step="-1"[^>]*>', page1.text)
    next1_match = re.search(r'<a[^>]*data-step="1"[^>]*>', page1.text)
    assert prev1_match is not None and next1_match is not None
    assert "btn-secondary" in prev1_match.group(0)
    assert _has_hidden_attr(prev1_match.group(0))
    assert "btn-secondary" in next1_match.group(0)
    assert not _has_hidden_attr(next1_match.group(0))

    for selector in (
        "data-news-feed",
        "data-items",
        "data-empty",
        "data-cover-wrap",
        "data-cover",
        "data-pinned",
        "data-category",
        "data-date",
        "data-title",
        "data-summary",
        "data-step",
        'aria-live="polite"',
        "<template>",
    ):
        assert selector in page1.text

    page2 = guest.get("/tin-lang-nghe?page=2&page_size=1")
    assert page2.status_code == 200
    assert "Notice without cover" in page2.text
    p2_items = re.search(r"<div data-items[^>]*>(.*?)</div>\s*<p data-empty", page2.text, re.DOTALL)
    assert p2_items is not None
    card2 = p2_items.group(1)
    assert re.search(r"<div data-cover-wrap[^>]*\bhidden\b", card2) is not None
    assert re.search(r"<img[^>]*data-cover[^>]*\bhidden\b", card2) is not None
    prev2_match = re.search(r'<a[^>]*data-step="-1"[^>]*>', page2.text)
    next2_match = re.search(r'<a[^>]*data-step="1"[^>]*>', page2.text)
    assert prev2_match is not None and next2_match is not None
    assert not _has_hidden_attr(prev2_match.group(0))
    assert _has_hidden_attr(next2_match.group(0))

    empty_resp = guest.get("/tin-lang-nghe?category=policy")
    assert empty_resp.status_code == 200
    empty_match = re.search(r"<p data-empty[^>]*>", empty_resp.text)
    assert empty_match is not None
    assert "surface-card" in empty_match.group(0)
    assert not _has_hidden_attr(empty_match.group(0))

    ws_resp = readers["verified"].get("/nghe-nhan/tin-tuc")
    assert ws_resp.status_code == 200
    assert "Internal power outage" in ws_resp.text
    assert "Festival with cover" in ws_resp.text
    ws_articles = re.findall(r"<article[^>]*>.*?</article>", ws_resp.text, re.DOTALL)
    outage_cards = [a for a in ws_articles if "Internal power outage" in a]
    festival_cards = [a for a in ws_articles if "Festival with cover" in a]
    assert len(outage_cards) == 1 and len(festival_cards) == 1
    assert re.search(r"<div data-cover-wrap[^>]*\bhidden\b", outage_cards[0]) is not None
    ws_fest_wrap = re.search(r"<div data-cover-wrap[^>]*>", festival_cards[0])
    assert ws_fest_wrap is not None and not _has_hidden_attr(ws_fest_wrap.group(0))

    news_js = Path("app/static/js/news_feed.js").read_text(encoding="utf-8")
    assert "data-cover-wrap" in news_js
