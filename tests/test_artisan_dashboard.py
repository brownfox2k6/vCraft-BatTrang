"""Tests for Artisan dashboard KPI aggregation, isolation, SVG geometry, and sidebar badges."""

import re
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.i18n import LANG_COOKIE_NAME
from app.models.auth import User, UserRole
from app.models.batch import BatchStatus, BatchType, ProductionBatch
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category, GlazeType, Product
from app.models.retail_order import (
    RetailOrder,
    RetailOrderItem,
    RetailOrderStatus,
    RetailPaymentMethod,
    RetailPaymentStatus,
)
from app.models.rfq import Rfq, RfqBid, RfqStatus, RfqTarget
from app.models.visit_booking import VisitBooking
from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind
from app.services.artisan_dashboard import (
    DONUT_CIRCUMFERENCE,
    artisan_sidebar_badges,
    build_artisan_dashboard,
)
from tests.conftest import ClientFactory
from tests.test_rfq_buyer_lifecycle import login, seed_user


def _ensure_category(db: Session) -> uuid.UUID:
    existing = db.scalar(select(Category.id).limit(1))
    if existing is not None:
        return existing
    cat = Category(
        slug=f"am-chen-{uuid.uuid4().hex[:6]}",
        name_vi="Ấm chén",
        name_en="Tea Sets",
        sort_order=1,
    )
    db.add(cat)
    db.flush()
    return cat.id


def _create_workshop(
    db: Session,
    *,
    owner_user_id: uuid.UUID,
    slug: str,
    name_vi: str,
    name_en: str,
    with_bank: bool = False,
) -> Workshop:
    workshop = Workshop(
        owner_user_id=owner_user_id,
        slug=slug,
        name_vi=name_vi,
        name_en=name_en,
        artisan_name="Nghệ nhân thử nghiệm",
        phone="0912345678",
        address_vi="Xã Bát Tràng, Thành phố Hà Nội",
        address_en="Bát Tràng Commune, Hanoi",
        history_vi="Lịch sử xưởng gốm truyền thống.",
        history_en="Traditional pottery workshop history.",
        opening_hours="08:00 - 17:30",
        is_verified=True,
        is_active=True,
        bank_bin="970436" if with_bank else None,
        bank_account_number="0123456789" if with_bank else None,
        bank_account_holder="XUONG GOM B" if with_bank else None,
    )
    db.add(workshop)
    db.flush()
    return workshop


def _create_product(
    db: Session,
    *,
    workshop_id: uuid.UUID,
    category_id: uuid.UUID,
    slug: str,
    name_vi: str,
    is_published: bool = True,
) -> Product:
    product = Product(
        workshop_id=workshop_id,
        category_id=category_id,
        slug=slug,
        name_vi=name_vi,
        name_en=name_vi,
        description_vi="Mô tả sản phẩm thủ công.",
        glaze_type=GlazeType.MEN_LAM.value,
        price_vnd=350_000,
        is_published=is_published,
        stock_quantity=10,
    )
    db.add(product)
    db.flush()
    return product


def _create_batch(
    db: Session,
    *,
    workshop_id: uuid.UUID,
    batch_code: str,
    status: BatchStatus,
) -> ProductionBatch:
    batch = ProductionBatch(
        batch_code=batch_code,
        workshop_id=workshop_id,
        batch_type=BatchType.EXHIBITION.value,
        title_vi=f"Lô {batch_code}",
        quantity=20,
        completed_quantity=20 if status == BatchStatus.COMPLETED else 0,
        status=status.value,
    )
    db.add(batch)
    db.flush()
    return batch


def _create_rfq_for_workshop(
    db: Session,
    *,
    buyer_user_id: uuid.UUID,
    workshop_id: uuid.UUID,
    rfq_code: str,
    status: RfqStatus,
    deadline: date,
    bid_status: str | None = None,
) -> Rfq:
    rfq = Rfq(
        rfq_code=rfq_code,
        buyer_user_id=buyer_user_id,
        title_vi=f"Đơn {rfq_code}",
        title_en=f"Order {rfq_code}",
        description_vi="Mô tả yêu cầu báo giá.",
        quantity=100,
        deadline=deadline,
        status=status.value,
    )
    db.add(rfq)
    db.flush()
    db.add(RfqTarget(rfq_id=rfq.id, workshop_id=workshop_id))
    if bid_status is not None:
        db.add(
            RfqBid(
                rfq_id=rfq.id,
                workshop_id=workshop_id,
                unit_price_vnd=150_000,
                max_quantity=100,
                lead_time_days=14,
                status=bid_status,
            )
        )
    db.flush()
    return rfq


def _create_retail_order(
    db: Session,
    *,
    buyer_user_id: uuid.UUID,
    workshop_id: uuid.UUID,
    product_id: uuid.UUID,
    order_code: str,
    status: RetailOrderStatus,
    created_at: datetime,
) -> RetailOrder:
    order = RetailOrder(
        order_code=order_code,
        buyer_user_id=buyer_user_id,
        workshop_id=workshop_id,
        recipient_name="Khách hàng",
        recipient_phone="0912345678",
        shipping_address="Xã Bát Tràng, Thành phố Hà Nội",
        payment_method=RetailPaymentMethod.COD.value,
        payment_status=RetailPaymentStatus.UNPAID.value,
        status=status.value,
        subtotal_vnd=350_000,
        shipping_fee_vnd=30_000,
        total_vnd=380_000,
        created_at=created_at,
    )
    db.add(order)
    db.flush()
    db.add(
        RetailOrderItem(
            order_id=order.id,
            product_id=product_id,
            product_name_snapshot_vi="Ấm trà men lam",
            product_name_snapshot_en="Cobalt Tea Pot",
            unit_price_vnd=350_000,
            quantity=1,
            line_total_vnd=350_000,
        )
    )
    db.flush()
    return order


def _create_booking(
    db: Session,
    *,
    workshop_id: uuid.UUID,
    booking_code: str,
    visit_date: date,
    status: str,
) -> VisitBooking:
    booking = VisitBooking(
        booking_code=booking_code,
        workshop_id=workshop_id,
        visitor_name="Khách tham quan",
        visitor_phone="0987654321",
        visit_date=visit_date,
        time_slot="morning",
        guest_count=4,
        status=status,
    )
    db.add(booking)
    db.flush()
    return booking


def _seed_two_workshops(db_url: str) -> dict[str, uuid.UUID]:
    buyer_email = "buyer-dash101@example.com"
    artisan_a_email = "artisan-a101@example.com"
    artisan_b_email = "artisan-b101@example.com"
    seed_user(db_url, buyer_email, UserRole.BUYER)
    seed_user(db_url, artisan_a_email, UserRole.ARTISAN)
    seed_user(db_url, artisan_b_email, UserRole.ARTISAN)

    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            buyer = db.scalar(select(User).where(User.email == buyer_email))
            user_a = db.scalar(select(User).where(User.email == artisan_a_email))
            user_b = db.scalar(select(User).where(User.email == artisan_b_email))
            assert buyer is not None and user_a is not None and user_b is not None

            cat_id = _ensure_category(db)
            ws_a = _create_workshop(
                db,
                owner_user_id=user_a.id,
                slug="xuong-a-101",
                name_vi="Xưởng Men Lam A",
                name_en="Cobalt Studio A",
                with_bank=False,
            )
            ws_b = _create_workshop(
                db,
                owner_user_id=user_b.id,
                slug="xuong-b-101",
                name_vi="Xưởng Men Ngọc B",
                name_en="Celadon Studio B",
                with_bank=True,
            )
            cert_asset = MediaAsset(
                owner_user_id=user_b.id,
                category=MediaCategory.CERTIFICATE.value,
                original_filename="cert-b.webp",
                width=800,
                height=600,
                size_bytes=12_345,
                thumb_path="cert/t.webp",
                medium_path="cert/m.webp",
                large_path="cert/l.webp",
            )
            db.add(cert_asset)
            db.flush()
            db.add(
                WorkshopMedia(
                    workshop_id=ws_b.id,
                    media_asset_id=cert_asset.id,
                    kind=WorkshopMediaKind.CERTIFICATE.value,
                )
            )

            # Workshop A: 2 published + 1 hidden product
            prod_a1 = _create_product(
                db, workshop_id=ws_a.id, category_id=cat_id, slug="sp-a1-101", name_vi="Ấm trà A1"
            )
            _create_product(
                db, workshop_id=ws_a.id, category_id=cat_id, slug="sp-a2-101", name_vi="Bình hoa A2"
            )
            _create_product(
                db,
                workshop_id=ws_a.id,
                category_id=cat_id,
                slug="sp-a3-101",
                name_vi="Ẩn A3",
                is_published=False,
            )
            # Workshop B: 1 published product
            prod_b1 = _create_product(
                db, workshop_id=ws_b.id, category_id=cat_id, slug="sp-b1-101", name_vi="Lọ hoa B1"
            )

            # Workshop A batches: 1 preparing, 1 shaping, 1 firing, 1 completed
            _create_batch(
                db, workshop_id=ws_a.id, batch_code="BT-A101-1", status=BatchStatus.PREPARING
            )
            _create_batch(
                db, workshop_id=ws_a.id, batch_code="BT-A101-2", status=BatchStatus.SHAPING
            )
            _create_batch(
                db, workshop_id=ws_a.id, batch_code="BT-A101-3", status=BatchStatus.FIRING
            )
            _create_batch(
                db, workshop_id=ws_a.id, batch_code="BT-A101-4", status=BatchStatus.COMPLETED
            )
            # Workshop B batch: 1 completed
            _create_batch(
                db, workshop_id=ws_b.id, batch_code="BT-B101-1", status=BatchStatus.COMPLETED
            )

            # Workshop A RFQs: 1 sent no bid, 1 bidding withdrawn bid, 1 bidding active bid
            _create_rfq_for_workshop(
                db,
                buyer_user_id=buyer.id,
                workshop_id=ws_a.id,
                rfq_code="RFQ-A101-1",
                status=RfqStatus.SENT,
                deadline=date(2027, 1, 10),
            )
            _create_rfq_for_workshop(
                db,
                buyer_user_id=buyer.id,
                workshop_id=ws_a.id,
                rfq_code="RFQ-A101-2",
                status=RfqStatus.BIDDING,
                deadline=date(2027, 1, 12),
                bid_status="withdrawn",
            )
            _create_rfq_for_workshop(
                db,
                buyer_user_id=buyer.id,
                workshop_id=ws_a.id,
                rfq_code="RFQ-A101-3",
                status=RfqStatus.BIDDING,
                deadline=date(2027, 1, 8),
                bid_status="active",
            )
            # Workshop B RFQ: 1 sent no bid
            _create_rfq_for_workshop(
                db,
                buyer_user_id=buyer.id,
                workshop_id=ws_b.id,
                rfq_code="RFQ-B101-1",
                status=RfqStatus.SENT,
                deadline=date(2027, 1, 20),
            )

            # Workshop A orders: pending, confirmed, delivered
            _create_retail_order(
                db,
                buyer_user_id=buyer.id,
                workshop_id=ws_a.id,
                product_id=prod_a1.id,
                order_code="DH-A101-1",
                status=RetailOrderStatus.PENDING,
                created_at=datetime(2027, 1, 5, 2, 0, tzinfo=UTC),
            )
            _create_retail_order(
                db,
                buyer_user_id=buyer.id,
                workshop_id=ws_a.id,
                product_id=prod_a1.id,
                order_code="DH-A101-2",
                status=RetailOrderStatus.CONFIRMED,
                created_at=datetime(2027, 1, 6, 2, 0, tzinfo=UTC),
            )
            _create_retail_order(
                db,
                buyer_user_id=buyer.id,
                workshop_id=ws_a.id,
                product_id=prod_a1.id,
                order_code="DH-A101-3",
                status=RetailOrderStatus.DELIVERED,
                created_at=datetime(2027, 1, 3, 2, 0, tzinfo=UTC),
            )
            # Workshop B order: 1 delivered (0 pending)
            _create_retail_order(
                db,
                buyer_user_id=buyer.id,
                workshop_id=ws_b.id,
                product_id=prod_b1.id,
                order_code="DH-B101-1",
                status=RetailOrderStatus.DELIVERED,
                created_at=datetime(2027, 1, 4, 2, 0, tzinfo=UTC),
            )

            # Workshop A bookings: 1 pending, 1 confirmed
            _create_booking(
                db,
                workshop_id=ws_a.id,
                booking_code="BK-A101-1",
                visit_date=date(2027, 1, 9),
                status="pending",
            )
            _create_booking(
                db,
                workshop_id=ws_a.id,
                booking_code="BK-A101-2",
                visit_date=date(2027, 1, 15),
                status="confirmed",
            )
            # Workshop B booking: 1 pending
            _create_booking(
                db,
                workshop_id=ws_b.id,
                booking_code="BK-B101-1",
                visit_date=date(2027, 1, 18),
                status="pending",
            )

            db.commit()
            return {"user_a": user_a.id, "user_b": user_b.id, "ws_a": ws_a.id, "ws_b": ws_b.id}
    finally:
        engine.dispose()


def test_artisan_dashboard_isolates_metrics_todos_and_svg_segments_per_workshop(
    clean_auth_db: str,
) -> None:
    ids = _seed_two_workshops(clean_auth_db)
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            summary_a = build_artisan_dashboard(db, ids["user_a"], "vi")
            badges_a = artisan_sidebar_badges(db, ids["user_a"])
            summary_b = build_artisan_dashboard(db, ids["user_b"], "en")
    finally:
        engine.dispose()

    assert summary_a.has_workshop is True
    assert summary_a.published_products_count == 2
    assert summary_a.total_batches_count == 4
    assert summary_a.batch_status_counts == {"planned": 1, "in_progress": 2, "completed": 1}
    assert summary_a.open_rfqs_pending_bid_count == 2
    assert summary_a.pending_retail_orders_count == 2
    assert summary_a.pending_bookings_count == 1
    assert summary_a.missing_profile.missing_vietqr is True
    assert summary_a.missing_profile.missing_certificate is True
    assert summary_a.missing_profile.has_missing is True

    assert badges_a.to_href_map() == {
        "/nghe-nhan/bao-gia": 2,
        "/nghe-nhan/don-hang": 2,
        "/nghe-nhan/lich-tham-quan": 1,
    }

    assert len(summary_a.recent_todos) == 5
    todo_codes_a = [item.code for item in summary_a.recent_todos]
    assert todo_codes_a == ["RFQ-A101-1", "DH-A101-1", "BK-A101-1", "RFQ-A101-2", "DH-A101-2"]
    assert all("B101" not in code for code in todo_codes_a)

    batch_dash_sum = sum(seg.dash_length for seg in summary_a.batch_donut_segments)
    assert abs(batch_dash_sum - DONUT_CIRCUMFERENCE) < 0.2
    order_dash_sum = sum(seg.dash_length for seg in summary_a.order_donut_segments)
    assert abs(order_dash_sum - DONUT_CIRCUMFERENCE) < 0.2

    # Workshop B must see strictly its own counts and zero missing profile warnings
    assert summary_b.has_workshop is True
    assert summary_b.published_products_count == 1
    assert summary_b.total_batches_count == 1
    assert summary_b.batch_status_counts == {"planned": 0, "in_progress": 0, "completed": 1}
    assert summary_b.open_rfqs_pending_bid_count == 1
    assert summary_b.pending_retail_orders_count == 0
    assert summary_b.pending_bookings_count == 1
    assert summary_b.missing_profile.missing_vietqr is False
    assert summary_b.missing_profile.missing_certificate is False
    assert summary_b.missing_profile.has_missing is False
    assert [item.code for item in summary_b.recent_todos] == ["RFQ-B101-1", "BK-B101-1"]


def test_artisan_dashboard_returns_zeroed_summary_when_user_has_no_workshop(
    clean_auth_db: str,
) -> None:
    email = "bare-artisan-101@example.com"
    seed_user(clean_auth_db, email, UserRole.ARTISAN)
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            user = db.scalar(select(User).where(User.email == email))
            assert user is not None
            summary = build_artisan_dashboard(db, user.id, "vi")
            badges = artisan_sidebar_badges(db, user.id)
    finally:
        engine.dispose()

    assert summary.has_workshop is False
    assert summary.published_products_count == 0
    assert summary.total_batches_count == 0
    assert summary.open_rfqs_pending_bid_count == 0
    assert summary.pending_retail_orders_count == 0
    assert summary.pending_bookings_count == 0
    assert summary.missing_profile.has_missing is False
    assert summary.recent_todos == ()
    assert badges.to_href_map() == {
        "/nghe-nhan/bao-gia": 0,
        "/nghe-nhan/don-hang": 0,
        "/nghe-nhan/lich-tham-quan": 0,
    }


def test_artisan_sidebar_badges_hide_zeros_and_distinguish_active_vs_inactive(
    clean_auth_db: str,
    make_client: ClientFactory,
) -> None:
    _seed_two_workshops(clean_auth_db)

    with make_client() as client_a:
        login(client_a, "artisan-a101@example.com")
        orders_html = client_a.get("/nghe-nhan/don-hang").text
        assert 'data-sidebar-badge="/nghe-nhan/bao-gia">2</span>' in orders_html
        assert 'data-sidebar-badge="/nghe-nhan/don-hang">2</span>' in orders_html
        assert 'data-sidebar-badge="/nghe-nhan/lich-tham-quan">1</span>' in orders_html
        assert (
            'bg-on-cobalt/20 text-on-cobalt" data-sidebar-badge="/nghe-nhan/don-hang">2</span>'
            in orders_html
        )
        assert (
            'bg-terracotta-soft text-terracotta" data-sidebar-badge="/nghe-nhan/bao-gia">2</span>'
            in orders_html
        )

    # Workshop B has 0 pending retail orders -> its /nghe-nhan/don-hang badge must stay hidden
    with make_client() as client_b:
        login(client_b, "artisan-b101@example.com")
        b_html = client_b.get("/nghe-nhan/bao-gia").text
        assert 'data-sidebar-badge="/nghe-nhan/bao-gia">1</span>' in b_html
        assert 'data-sidebar-badge="/nghe-nhan/lich-tham-quan">1</span>' in b_html
        assert 'data-sidebar-badge="/nghe-nhan/don-hang"' not in b_html
        assert (
            'bg-on-cobalt/20 text-on-cobalt" data-sidebar-badge="/nghe-nhan/bao-gia">1</span>'
            in b_html
        )


def test_artisan_portal_ssr_renders_kpis_banner_svg_charts_todos_and_i18n(
    clean_auth_db: str,
    make_client: ClientFactory,
) -> None:
    _seed_two_workshops(clean_auth_db)
    seed_user(clean_auth_db, "buyer-rbac101@example.com", UserRole.BUYER)
    seed_user(clean_auth_db, "admin-rbac101@example.com", UserRole.ADMIN)
    seed_user(clean_auth_db, "bare-ssr101@example.com", UserRole.ARTISAN)

    with make_client() as guest:
        assert guest.get("/nghe-nhan", follow_redirects=False).status_code == 303

    for email in ("buyer-rbac101@example.com", "admin-rbac101@example.com"):
        with make_client() as denied:
            login(denied, email)
            assert denied.get("/nghe-nhan").status_code == 403

    with make_client() as client_a:
        login(client_a, "artisan-a101@example.com")
        for lang, expected_aria_part in (
            ("vi", "Biểu đồ phân bổ"),
            ("en", "distribution chart"),
        ):
            client_a.cookies.set(LANG_COOKIE_NAME, lang)
            resp = client_a.get("/nghe-nhan")
            assert resp.status_code == 200
            assert "no-store" in resp.headers.get("cache-control", "")
            vary = [v.strip().lower() for v in resp.headers.get("vary", "").split(",") if v]
            assert "cookie" in vary
            html = resp.text

            assert "data-profile-reminder" in html
            assert 'href="/nghe-nhan/ho-so"' in html
            for key, value in (
                ("published_products", 2),
                ("total_batches", 4),
                ("open_rfqs", 2),
                ("pending_actions", 3),
            ):
                assert f'data-kpi="{key}">{value}</dd>' in html

            for chart_id in ("artisan-batches", "artisan-orders"):
                assert f'data-chart="{chart_id}"' in html
                section = html.split(f'data-chart="{chart_id}"', 1)[1].split("</section>", 1)[0]
                svg_match = re.search(r"<svg\b[^>]*>.*?</svg>", section, flags=re.DOTALL)
                assert svg_match is not None
                svg = svg_match.group(0)
                assert 'role="img"' in svg
                aria_match = re.search(r'aria-label="([^"]+)"', svg)
                assert aria_match is not None
                aria_text = aria_match.group(1)
                assert "\u00a0" not in aria_text
                assert expected_aria_part in aria_text
                assert "var(--color-" in svg
                assert not re.search(r"#[0-9a-fA-F]{3,6}\b", svg)

            todos_section = html.split("data-artisan-todos", 1)[1].split("</section>", 1)[0]
            for code in ("DH-A101-1", "DH-A101-2", "BK-A101-1", "RFQ-A101-1", "RFQ-A101-2"):
                assert code in todos_section
            assert "B101" not in todos_section

    # Workshop B has both VietQR & certificate -> banner hidden
    with make_client() as client_b:
        login(client_b, "artisan-b101@example.com")
        html_b = client_b.get("/nghe-nhan").text
        assert "data-profile-reminder" not in html_b
        assert 'data-kpi="published_products">1</dd>' in html_b
        assert 'data-kpi="pending_actions">1</dd>' in html_b

    # Bare Artisan with no Workshop row still receives HTTP 200 with zeroed KPIs
    with make_client() as bare:
        login(bare, "bare-ssr101@example.com")
        bare_resp = bare.get("/nghe-nhan")
        assert bare_resp.status_code == 200
        assert 'data-kpi="published_products">0</dd>' in bare_resp.text
        assert 'data-kpi="pending_actions">0</dd>' in bare_resp.text
        assert "data-profile-reminder" not in bare_resp.text
