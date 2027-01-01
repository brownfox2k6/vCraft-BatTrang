"""Live Management Board totals and production progress for submitted RFQs."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import RowMapping, func, select
from sqlalchemy.orm import Session

from app.models.batch import ProductionBatch
from app.models.product import Product
from app.models.retail_order import RetailOrder, RetailOrderStatus
from app.models.rfq import Rfq, RfqAllocation, RfqStatus
from app.models.visit_booking import VisitBooking
from app.models.workshop import Workshop, WorkshopApplication, WorkshopApplicationStatus
from app.services.artisan_dashboard import (
    BarMetric,
    DonutSegment,
    build_donut_segments,
    build_vertical_bars,
)

OPEN = (RfqStatus.SENT, RfqStatus.BIDDING, RfqStatus.ACCEPTED, RfqStatus.IN_PRODUCTION)
_PENDING_RETAIL_ORDER_STATUSES: tuple[str, ...] = (
    RetailOrderStatus.PENDING.value,
    RetailOrderStatus.CONFIRMED.value,
)


@dataclass(frozen=True)
class AdminDashboardCharts:
    """SVG donut and column chart datasets for the Management Board overview."""

    rfq_total: int
    rfq_status_counts: dict[str, int]
    rfq_donut_segments: tuple[DonutSegment, ...]
    activity_bars: tuple[BarMetric, ...]


def dashboard_charts(db: Session) -> AdminDashboardCharts:
    """Compute RFQ status distribution and village-wide activity metrics."""
    bidding_open, in_production, delivered, cancelled = db.execute(
        select(
            func.count().filter(Rfq.status.in_((RfqStatus.SENT.value, RfqStatus.BIDDING.value))),
            func.count().filter(
                Rfq.status.in_((RfqStatus.ACCEPTED.value, RfqStatus.IN_PRODUCTION.value))
            ),
            func.count().filter(Rfq.status == RfqStatus.DELIVERED.value),
            func.count().filter(Rfq.status == RfqStatus.CANCELLED.value),
        )
    ).one()
    rfq_counts = {
        "bidding_open": int(bidding_open),
        "in_production": int(in_production),
        "delivered": int(delivered),
        "cancelled": int(cancelled),
    }
    rfq_total = sum(rfq_counts.values())
    rfq_segments = build_donut_segments(
        (
            ("bidding_open", rfq_counts["bidding_open"], "var(--color-terracotta)"),
            ("in_production", rfq_counts["in_production"], "var(--color-cobalt)"),
            ("delivered", rfq_counts["delivered"], "var(--color-sage)"),
            ("cancelled", rfq_counts["cancelled"], "var(--color-ink-muted)"),
        )
    )

    products_count = int(
        db.scalar(select(func.count()).select_from(Product).where(Product.is_published.is_(True)))
        or 0
    )
    batches_count = int(db.scalar(select(func.count()).select_from(ProductionBatch)) or 0)
    orders_count = int(
        db.scalar(
            select(func.count())
            .select_from(RetailOrder)
            .where(RetailOrder.status != RetailOrderStatus.CANCELLED.value)
        )
        or 0
    )
    visits_count = int(
        db.scalar(
            select(func.count()).select_from(VisitBooking).where(VisitBooking.status != "cancelled")
        )
        or 0
    )
    activity_bars = build_vertical_bars(
        (
            ("products", products_count, "var(--color-cobalt)"),
            ("batches", batches_count, "var(--color-terracotta)"),
            ("retail_orders", orders_count, "var(--color-sage)"),
            ("visits", visits_count, "var(--color-ink-muted)"),
        )
    )
    return AdminDashboardCharts(
        rfq_total=rfq_total,
        rfq_status_counts=rfq_counts,
        rfq_donut_segments=rfq_segments,
        activity_bars=activity_bars,
    )


def admin_sidebar_badges(db: Session) -> dict[str, int]:
    """Return pending counts displayed on the Management Board sidebar."""
    pending_apps = int(
        db.scalar(
            select(func.count())
            .select_from(WorkshopApplication)
            .where(WorkshopApplication.status == WorkshopApplicationStatus.PENDING)
        )
        or 0
    )
    open_rfqs = int(
        db.scalar(select(func.count()).select_from(Rfq).where(Rfq.status.in_(OPEN))) or 0
    )
    pending_orders = int(
        db.scalar(
            select(func.count())
            .select_from(RetailOrder)
            .where(RetailOrder.status.in_(_PENDING_RETAIL_ORDER_STATUSES))
        )
        or 0
    )
    return {
        "/quan-tri/ho-so-cho-duyet": pending_apps,
        "/quan-tri/dieu-phoi": open_rfqs,
        "/quan-tri/don-hang": pending_orders,
    }


def dashboard_totals(db: Session) -> dict[str, int]:
    open_orders, quantity = db.execute(
        select(
            func.count().filter(Rfq.status.in_(OPEN)),
            func.coalesce(
                func.sum(Rfq.quantity).filter(
                    Rfq.status.in_((RfqStatus.ACCEPTED, RfqStatus.IN_PRODUCTION))
                ),
                0,
            ),
        )
    ).one()
    return {
        "workshops": db.scalar(
            select(func.count())
            .select_from(Workshop)
            .where(Workshop.is_verified.is_(True), Workshop.is_active.is_(True))
        )
        or 0,
        "pending": db.scalar(
            select(func.count())
            .select_from(WorkshopApplication)
            .where(WorkshopApplication.status == WorkshopApplicationStatus.PENDING)
        )
        or 0,
        "open": open_orders,
        "quantity": quantity,
    }


def dashboard_orders(db: Session, *, open_only: bool) -> Sequence[RowMapping]:
    stmt = (
        select(
            Rfq.rfq_code,
            Rfq.title_vi,
            Rfq.title_en,
            Rfq.status,
            Rfq.quantity,
            func.coalesce(func.sum(RfqAllocation.completed_quantity), 0).label("completed"),
        )
        .outerjoin(RfqAllocation, RfqAllocation.rfq_id == Rfq.id)
        .group_by(Rfq.id)
        .order_by(Rfq.created_at.desc(), Rfq.rfq_code.desc())
    )
    if open_only:
        stmt = stmt.where(Rfq.status.in_(OPEN))
    else:
        stmt = stmt.where(Rfq.status != RfqStatus.DRAFT).limit(20)
    return db.execute(stmt).mappings().all()
