"""Management Board overview, coordination queue and audit search on PostgreSQL."""

import re
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.i18n import LANG_COOKIE_NAME
from app.models.audit import AuditLog
from app.models.auth import User, UserRole
from app.models.batch import BatchStatus, BatchType, ProductionBatch
from app.models.product import Category, GlazeType, Product
from app.models.retail_order import (
    RetailOrder,
    RetailOrderStatus,
    RetailPaymentMethod,
    RetailPaymentStatus,
)
from app.models.visit_booking import VisitBooking
from app.models.workshop import Workshop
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


def test_admin_sidebar_badges_hide_zeros_and_show_live_pending_counts(
    awarded_order: Order, make_client: ClientFactory
) -> None:
    order = awarded_order
    seed_user(order.inbox.db_url, "board-badge101@example.com", UserRole.ADMIN)
    with make_client() as admin:
        login(admin, "board-badge101@example.com")
        empty_html = admin.get("/quan-tri/nhat-ky").text
        assert 'data-sidebar-badge="/quan-tri/ho-so-cho-duyet"' not in empty_html
        assert 'data-sidebar-badge="/quan-tri/don-hang"' not in empty_html
        assert (
            'bg-terracotta-soft text-terracotta" data-sidebar-badge="/quan-tri/dieu-phoi">2</span>'
            in empty_html
        )

        _submit_application(admin, email="pending-badge101@example.com")
        queue_html = admin.get("/quan-tri/dieu-phoi").text
        assert 'data-sidebar-badge="/quan-tri/ho-so-cho-duyet">1</span>' in queue_html
        assert (
            'bg-on-cobalt/20 text-on-cobalt" data-sidebar-badge="/quan-tri/dieu-phoi">2</span>'
            in queue_html
        )
        assert 'data-sidebar-badge="/quan-tri/don-hang"' not in queue_html


def test_admin_portal_renders_svg_charts_on_overview_only_and_is_localized(
    awarded_order: Order, make_client: ClientFactory
) -> None:
    order = awarded_order
    seed_user(order.inbox.db_url, "board-chart101@example.com", UserRole.ADMIN)
    engine = create_engine(order.inbox.db_url)
    try:
        with Session(engine) as db:
            ws = db.query(Workshop).first()
            buyer = db.query(User).filter(User.role == UserRole.BUYER.value).first()
            assert ws is not None and buyer is not None
            cat = db.query(Category).first()
            if cat is None:
                cat = Category(
                    slug=f"cat-101-{uuid.uuid4().hex[:6]}",
                    name_vi="Bình hoa",
                    name_en="Vases",
                    sort_order=1,
                )
                db.add(cat)
                db.flush()
            base_products = db.query(Product).filter(Product.is_published.is_(True)).count()
            base_batches = db.query(ProductionBatch).count()
            base_orders = (
                db.query(RetailOrder)
                .filter(RetailOrder.status != RetailOrderStatus.CANCELLED.value)
                .count()
            )
            base_visits = db.query(VisitBooking).filter(VisitBooking.status != "cancelled").count()
            db.add(
                Product(
                    workshop_id=ws.id,
                    category_id=cat.id,
                    slug=f"prod-chart-101-{uuid.uuid4().hex[:6]}",
                    name_vi="Bình gốm Bát Tràng",
                    description_vi="Mô tả.",
                    glaze_type=GlazeType.MEN_LAM.value,
                    price_vnd=500_000,
                    is_published=True,
                )
            )
            db.add(
                ProductionBatch(
                    batch_code=f"BT-C{uuid.uuid4().hex[:5].upper()}",
                    workshop_id=ws.id,
                    batch_type=BatchType.EXHIBITION.value,
                    title_vi="Lô biểu đồ",
                    quantity=10,
                    status=BatchStatus.FIRING.value,
                )
            )
            db.add(
                RetailOrder(
                    order_code=f"DH-C{uuid.uuid4().hex[:5].upper()}",
                    buyer_user_id=buyer.id,
                    workshop_id=ws.id,
                    recipient_name="Khách",
                    recipient_phone="0912345678",
                    shipping_address="Xã Bát Tràng, Thành phố Hà Nội",
                    payment_method=RetailPaymentMethod.COD.value,
                    payment_status=RetailPaymentStatus.UNPAID.value,
                    status=RetailOrderStatus.PENDING.value,
                    subtotal_vnd=500_000,
                    shipping_fee_vnd=30_000,
                    total_vnd=530_000,
                    created_at=datetime(2027, 1, 5, 3, 0, tzinfo=UTC),
                )
            )
            db.add(
                VisitBooking(
                    booking_code=f"BK-C{uuid.uuid4().hex[:5].upper()}",
                    workshop_id=ws.id,
                    visitor_name="Khách tham quan",
                    visitor_phone="0987654321",
                    visit_date=date(2027, 1, 15),
                    time_slot="afternoon",
                    guest_count=3,
                    status="pending",
                )
            )
            db.commit()
    finally:
        engine.dispose()

    with make_client() as admin:
        login(admin, "board-chart101@example.com")
        for lang, rfq_aria_part, act_aria_part in (
            ("vi", "Biểu đồ phân bổ", "Biểu đồ cột"),
            ("en", "distribution chart", "bar chart"),
        ):
            admin.cookies.set(LANG_COOKIE_NAME, lang)
            html = admin.get("/quan-tri").text
            for chart_id, expected_aria in (
                ("admin-rfq-status", rfq_aria_part),
                ("admin-village-activity", act_aria_part),
            ):
                assert f'data-chart="{chart_id}"' in html
                section = html.split(f'data-chart="{chart_id}"', 1)[1].split("</section>", 1)[0]
                svg_match = re.search(r"<svg\b[^>]*>.*?</svg>", section, flags=re.DOTALL)
                assert svg_match is not None
                svg = svg_match.group(0)
                assert 'role="img"' in svg
                aria_match = re.search(r'aria-label="([^"]+)"', svg)
                assert aria_match is not None
                assert "\u00a0" not in aria_match.group(1)
                assert expected_aria in aria_match.group(1)
                assert "var(--color-" in svg
                assert not re.search(r"#[0-9a-fA-F]{3,6}\b", svg)
            assert 'data-sidebar-badge="/quan-tri/don-hang">1</span>' in html
            assert 'data-kpi="workshops">3</dd>' in html
            assert f'data-activity-count="products">{base_products + 1}</span>' in html
            assert f'data-activity-count="batches">{base_batches + 1}</span>' in html
            assert f'data-activity-count="retail_orders">{base_orders + 1}</span>' in html
            assert f'data-activity-count="visits">{base_visits + 1}</span>' in html

        queue_html = admin.get("/quan-tri/dieu-phoi").text
        assert 'data-chart="admin-rfq-status"' not in queue_html
        assert 'data-chart="admin-village-activity"' not in queue_html
