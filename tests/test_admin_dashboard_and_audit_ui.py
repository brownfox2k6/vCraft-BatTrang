"""Management Board overview, coordination queue and audit search on PostgreSQL."""

from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.i18n import LANG_COOKIE_NAME
from app.models.audit import AuditLog
from app.models.auth import UserRole
from tests import test_artisan_rfq_bids, test_rfq_production_progress
from tests.conftest import ClientFactory
from tests.test_admin_workshop_review import _submit_application
from tests.test_rfq_buyer_lifecycle import login, seed_user
from tests.test_rfq_production_progress import Order

AUDIT = "/api/admin/audit-logs"
awarded_inbox = test_artisan_rfq_bids.inbox
awarded_order = test_rfq_production_progress.order


def test_audit_filters_include_the_whole_vietnam_day_and_count_all_matches(
    clean_auth_db: str, make_client: ClientFactory
) -> None:
    email = "board31@example.com"
    seed_user(clean_auth_db, email, UserRole.ADMIN)
    engine = create_engine(clean_auth_db)
    with Session(engine) as db:
        for timestamp, actor, target, action in (
            ("2030-05-01T16:59:59+00:00", email, "rfq", "rfq.accepted"),
            ("2030-05-01T17:00:00+00:00", email, "rfq", "rfq.accepted"),
            ("2030-05-02T16:59:59+00:00", email, "rfq", "rfq.accepted"),
            ("2030-05-02T17:00:00+00:00", email, "rfq", "rfq.accepted"),
            ("2030-05-02T01:00:00+00:00", "other@example.com", "rfq", "rfq.accepted"),
            ("2030-05-02T01:00:00+00:00", email, "bid", "rfq.accepted"),
            ("2030-05-02T01:00:00+00:00", email, "rfq", "rfq.cancelled"),
        ):
            db.add(
                AuditLog(
                    actor_email=actor,
                    action=action,
                    target_type=target,
                    created_at=datetime.fromisoformat(timestamp),
                )
            )
        db.commit()
    engine.dispose()
    with make_client() as client:
        login(client, email)
        params = dict(
            action="rfq.accepted",
            actor_email=email.upper(),
            target_type="rfq",
            from_date="2030-05-02",
            to_date="2030-05-02",
            limit="1",
        )
        for offset, display in enumerate(("02/05/2030 23:59", "02/05/2030 00:00")):
            result = client.get(AUDIT, params={**params, "offset": str(offset)}).json()
            assert result["meta"] == {"count": 1, "limit": 1, "offset": offset, "total": 2}
            assert result["data"][0]["created_at_display"] == display
        end = client.get(AUDIT, params={**params, "offset": "2"}).json()
        assert end["data"] == [] and end["meta"]["total"] == 2


def test_board_counts_and_aggregate_progress(
    awarded_order: Order, make_client: ClientFactory
) -> None:
    order = awarded_order
    seed_user(order.inbox.db_url, "board31@example.com", UserRole.ADMIN)
    with make_client() as admin:
        _submit_application(admin, email="pending31@example.com")
        login(admin, "board31@example.com")

        def check_counts(open_count: int, production: int) -> str:
            html = admin.get("/quan-tri").text
            for key, value in (
                ("workshops", 3),
                ("pending", 1),
                ("open", open_count),
                ("quantity", production),
            ):
                assert f'data-kpi="{key}">{value}</dd>' in html
            return html

        check_counts(2, 80)
        for shop, key, done in zip(order.shops, order.ids, (10, 20, 10), strict=True):
            url = f"/api/artisan/rfq-allocations/{key}"
            assert shop.post(url + "/start-production").is_success
            assert shop.patch(
                url + "/progress", json={"stage": "firing", "completed_quantity": done}
            ).is_success
        detail = f"/quan-tri/dieu-phoi/{order.inbox.code}"
        assert "50%" in check_counts(2, 80)
        queue = admin.get("/quan-tri/dieu-phoi").text
        assert detail in queue and "50%" in queue and order.inbox.only_a in queue
        for shop, key, qty in zip(order.shops, order.ids, (20, 30, 30), strict=True):
            assert shop.patch(
                f"/api/artisan/rfq-allocations/{key}/progress",
                json={"stage": "delivered", "completed_quantity": qty},
            ).is_success
        assert detail in check_counts(1, 0)
        assert detail not in admin.get("/quan-tri/dieu-phoi").text


def test_admin_workspace_headers_show_the_localized_section(
    clean_auth_db: str, make_client: ClientFactory
) -> None:
    email = "board85@example.com"
    seed_user(clean_auth_db, email, UserRole.ADMIN)
    with make_client() as admin:
        login(admin, email)
        for lang, role, overview, queue, audit in (
            ("vi", "Ban Quản lý", "Tổng quan làng nghề", "Điều phối đơn", "Nhật ký hệ thống"),
            (
                "en",
                "Management Board",
                "Village Overview",
                "Order coordination",
                "System audit log",
            ),
        ):
            admin.cookies.set(LANG_COOKIE_NAME, lang)
            for path, section in (
                ("/quan-tri", overview),
                ("/quan-tri/dieu-phoi", queue),
                ("/quan-tri/nhat-ky", audit),
            ):
                html = admin.get(path).text
                header = html.split("<header", 1)[1].split("</header>", 1)[0]
                normalized = " ".join(header.split())
                assert f"{role} · {section}" in normalized
                assert f"{role} · {role}" not in normalized


def test_admin_pages_and_audit_api_require_admin(
    clean_auth_db: str, make_client: ClientFactory
) -> None:
    pages = ("/quan-tri", "/quan-tri/dieu-phoi", "/quan-tri/nhat-ky")
    with make_client() as guest:
        for path in pages:
            assert guest.get(path, follow_redirects=False).status_code == 303
        assert guest.get(AUDIT).status_code == 401
    for role in (UserRole.BUYER, UserRole.ARTISAN, UserRole.ADMIN):
        email = f"{role.value}@example.com"
        seed_user(clean_auth_db, email, role)
        with make_client() as client:
            login(client, email)
            for path in (*pages, AUDIT):
                response = client.get(path)
                assert response.status_code == (200 if role == UserRole.ADMIN else 403)
                if role == UserRole.ADMIN and path in pages:
                    assert 'href="/quan-tri/nhat-ky"' in response.text
                    assert "no-store" in response.headers["cache-control"]
                    if path.endswith("nhat-ky"):
                        assert "auth.login_success" in response.text and email in response.text
