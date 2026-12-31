"""Integration tests for the vCraft Bat Trang Design System and base layouts."""

from fastapi.testclient import TestClient

from app.core.templating import create_templates


def test_homepage_renders_brand_shell_without_play_cdn(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")

    html = response.text
    assert "<title>vCraft Bát Tràng</title>" in html
    assert "/static/css/app.css" in html
    assert "/static/js/layout.js" in html
    assert "cdn.tailwindcss.com" not in html

    # Brand identity, core public navigation links, account, and primary RFQ CTA.
    assert "vCraft" in html
    assert "Bát Tràng" in html
    for path in (
        "/kham-pha",
        "/xuong",
        "/ban-do",
        "/tin-lang-nghe",
        "/dang-nhap",
        "/yeu-cau-bao-gia/tao",
    ):
        assert f'href="{path}"' in html

    # Mobile navigation control and semantic landmarks.
    assert "<header" in html
    assert "<main" in html
    assert "<footer" in html
    assert 'data-drawer-toggle="mobile-nav"' in html


def test_compiled_stylesheet_exposes_brand_tokens_fonts_and_fluid_typography(
    client: TestClient,
) -> None:
    response = client.get("/static/css/app.css")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")

    css = response.text.lower()
    assert len(css) > 1000

    # Brand palette tokens: cream, cobalt glaze (men lam), terracotta (nau dat).
    assert "#fbf7f0" in css
    assert "#1e4e79" in css
    assert "#8b4513" in css

    # Vietnamese-ready display and body typography plus Fluid Typography clamp().
    assert "lora" in css
    assert "be vietnam pro" in css
    assert "clamp(" in css


def test_workspace_layout_renders_reusable_sidebar_and_shared_design_system() -> None:
    templates = create_templates()
    child_template = templates.env.from_string(
        '{% extends "layouts/workspace.html" %}'
        "{% block workspace_content %}<h1>Điều phối đơn RFQ-026</h1>{% endblock %}"
    )

    html = child_template.render(
        page_title="Điều phối đơn",
        workspace_role_label="Ban Quản lý",
        sidebar_items=[
            {"label": "Tổng quan", "href": "/quan-tri", "active": False},
            {"label": "Điều phối đơn", "href": "/quan-tri/dieu-phoi", "active": True},
        ],
    )

    assert "<title>Điều phối đơn | vCraft Bát Tràng</title>" in html
    assert "/static/css/app.css" in html
    assert "cdn.tailwindcss.com" not in html
    assert "vCraft" in html
    assert "Bát Tràng" in html
    header = html.split("<header", 1)[1].split("</header>", 1)[0]
    assert "Ban Quản lý · Điều phối đơn" in header
    assert "<aside" in html
    assert "<main" in html
    assert 'href="/quan-tri"' in html
    assert 'href="/quan-tri/dieu-phoi"' in html
    assert "Điều phối đơn RFQ-026" in html
    assert 'data-drawer-toggle="workspace-sidebar"' in html


def test_workspace_header_omits_separator_for_empty_or_repeated_title() -> None:
    template = create_templates().get_template("layouts/workspace.html")
    for title in ("", "Artisan"):
        html = template.render(workspace_role_label="Artisan", page_title=title, lang="en")
        header = html.split("<header", 1)[1].split("</header>", 1)[0]
        assert "Artisan" in header and "Artisan ·" not in header


def test_subpage_and_workspace_default_titles_follow_brand_suffix_convention() -> None:
    templates = create_templates()

    subpage_template = templates.env.from_string(
        '{% extends "base.html" %}{% block content %}<h1>Bản đồ</h1>{% endblock %}'
    )
    subpage_html = subpage_template.render(page_title="Bản đồ")
    assert "<title>Bản đồ | vCraft Bát Tràng</title>" in subpage_html

    workspace_template = templates.env.from_string(
        '{% extends "layouts/workspace.html" %}'
        "{% block workspace_content %}<p>Nội dung</p>{% endblock %}"
    )
    assert "<title>Không gian làm việc | vCraft Bát Tràng</title>" in workspace_template.render(
        lang="vi", sidebar_items=[]
    )
    assert "<title>Workspace | vCraft Bát Tràng</title>" in workspace_template.render(
        lang="en", sidebar_items=[]
    )


def test_compiled_stylesheet_exposes_visual_craft_tokens_and_surface_hierarchy(
    client: TestClient,
) -> None:
    response = client.get("/static/css/app.css")

    assert response.status_code == 200
    css = response.text.lower()

    # Positive status semantic tokens (Light & Dark) for open/completed badges.
    assert "--color-sage" in css
    assert "--color-sage-soft" in css
    assert "#1e6b47" in css
    assert "#6ed4a0" in css

    # Elevation hierarchy and interactive surface utilities.
    assert ".surface-card-interactive" in css
    assert ".surface-subtle" in css
    assert "translatey" in css or "translate:" in css


def test_guest_header_groups_theme_and_language_controls_in_preferences_menu(
    client: TestClient,
) -> None:
    response = client.get("/")

    assert response.status_code == 200
    html = response.text
    header_html = html.split("<header", 1)[1].split("</header>", 1)[0]

    assert 'data-dropdown-toggle="account-menu"' in header_html
    assert "data-theme-toggle" in header_html
    assert 'action="/lang"' in header_html


def test_login_page_hides_redundant_login_button_in_header(client: TestClient) -> None:
    response = client.get("/dang-nhap")

    assert response.status_code == 200
    header_html = response.text.split("<header", 1)[1].split("</header>", 1)[0]
    assert 'href="/dang-nhap"' not in header_html


def test_workshop_list_card_avoids_duplicate_name_in_placeholder_and_aligns_footer() -> None:
    templates = create_templates()
    html = templates.env.get_template("workshops/list.html").render(
        lang="vi",
        current_url="/xuong",
        current_user=None,
        active_nav="workshops",
        filter_q="",
        filter_open_now=None,
        filter_has_experience=None,
        has_active_filters=False,
        total=1,
        page=1,
        total_pages=1,
        prev_url=None,
        next_url=None,
        workshops=[
            {
                "slug": "xuong-an-gom",
                "name": "Xưởng An Gốm",
                "artisan_name": "Nghệ nhân Nguyễn Văn An",
                "tagline": "Gìn giữ nét mộc truyền thống",
                "address": "Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
                "opening_hours": "08:00 - 17:30",
                "is_open_now": True,
                "has_experience": True,
                "cover_image": None,
            }
        ],
    )

    article_html = html.split("<article", 1)[1].split("</article>", 1)[0]
    assert article_html.count("Xưởng An Gốm") == 1
    assert "surface-card-interactive" in article_html
    assert "mt-auto" in article_html
    assert "text-sage" in article_html


def test_workshop_detail_hides_duplicate_header_ctas_on_desktop() -> None:
    templates = create_templates()
    html = templates.env.get_template("workshops/detail.html").render(
        lang="vi",
        current_url="/xuong/xuong-an-gom",
        current_user=None,
        active_nav="workshops",
        workshop={
            "slug": "xuong-an-gom",
            "name": "Xưởng An Gốm",
            "artisan_name": "Nghệ nhân Nguyễn Văn An",
            "tagline": "Gìn giữ nét mộc truyền thống",
            "history": "Bốn đời làm gốm tại Bát Tràng.",
            "address": "Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
            "opening_hours": "08:00 - 17:30",
            "phone": "0912345678",
            "is_open_now": True,
            "has_experience": False,
            "experience_desc": None,
            "gallery_photos": [],
            "certificate_photos": [],
        },
    )

    header_section = html.split("<section", 1)[1].split("</section>", 1)[0]
    assert "lg:hidden" in header_section
    assert "/ban-do?workshop=xuong-an-gom" in header_section


def test_auth_pages_expose_bilingual_password_visibility_toggles(client: TestClient) -> None:
    vi_login = client.get("/dang-nhap")
    assert vi_login.status_code == 200
    assert 'data-password-toggle="login-password"' in vi_login.text
    assert 'aria-pressed="false"' in vi_login.text
    assert 'aria-label="Hiện mật khẩu"' in vi_login.text

    vi_register = client.get("/dang-ky")
    assert vi_register.status_code == 200
    assert 'data-password-toggle="register-password"' in vi_register.text
    assert 'data-password-toggle="register-confirm-password"' in vi_register.text

    client.cookies.set("vcraft_lang", "en")
    en_login = client.get("/dang-nhap")
    assert en_login.status_code == 200
    assert 'aria-label="Show password"' in en_login.text


def test_workshop_application_page_exposes_bilingual_password_visibility_toggles(
    client: TestClient,
) -> None:
    vi_apply = client.get("/dang-ky-xuong")
    assert vi_apply.status_code == 200
    assert 'data-password-toggle="apply-password"' in vi_apply.text
    assert 'data-password-toggle="apply-confirm-password"' in vi_apply.text
    assert 'aria-pressed="false"' in vi_apply.text
    assert 'aria-label="Hiện mật khẩu"' in vi_apply.text

    client.cookies.set("vcraft_lang", "en")
    en_apply = client.get("/dang-ky-xuong")
    assert en_apply.status_code == 200
    assert 'data-password-toggle="apply-password"' in en_apply.text
    assert 'data-password-toggle="apply-confirm-password"' in en_apply.text
    assert 'aria-label="Show password"' in en_apply.text
