"""Read-only KPI aggregation, todos, sidebar badges, and SVG chart geometry for Artisan portal."""

import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.orm import Session

from app.i18n import Lang
from app.i18n.fallback import localized_field
from app.i18n.formatting import VIETNAM_TZ, format_date
from app.models.batch import BatchStatus, ProductionBatch
from app.models.product import Product
from app.models.retail_order import RetailOrder, RetailOrderStatus
from app.models.rfq import Rfq, RfqBid, RfqStatus, RfqTarget
from app.models.visit_booking import VisitBooking
from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind

DONUT_RADIUS = 44.0
DONUT_CIRCUMFERENCE = 2.0 * math.pi * DONUT_RADIUS

_IN_PROGRESS_BATCH_STATUSES: tuple[str, ...] = (
    BatchStatus.SHAPING.value,
    BatchStatus.GLAZING.value,
    BatchStatus.FIRING.value,
)
_OPEN_RFQ_STATUSES: tuple[str, ...] = (RfqStatus.SENT.value, RfqStatus.BIDDING.value)
_PENDING_ORDER_STATUSES: tuple[str, ...] = (
    RetailOrderStatus.PENDING.value,
    RetailOrderStatus.CONFIRMED.value,
)
_IN_PROGRESS_ORDER_STATUSES: tuple[str, ...] = (
    RetailOrderStatus.PROCESSING.value,
    RetailOrderStatus.SHIPPING.value,
)


@dataclass(frozen=True)
class DonutSegment:
    """Stroke-dasharray geometry for one slice of a semantic-token SVG donut chart."""

    key: str
    count: int
    pct: int
    dash_length: float
    dash_gap: float
    dash_offset: float
    color_var: str


@dataclass(frozen=True)
class BarMetric:
    """Rectangle geometry for one column in a viewBox='0 0 240 120' SVG bar chart."""

    key: str
    count: int
    bar_x: float
    bar_y: float
    bar_width: float
    bar_height: float
    value_y: float
    color_var: str


@dataclass(frozen=True)
class MissingProfileFlags:
    """Flags prompting an Artisan workshop to finish VietQR or certificate setup."""

    missing_vietqr: bool = False
    missing_certificate: bool = False

    @property
    def has_missing(self) -> bool:
        return self.missing_vietqr or self.missing_certificate


@dataclass(frozen=True)
class ArtisanTodoItem:
    """Actionable pending item shown in the Artisan dashboard 'needs action' list."""

    kind: str
    code: str
    title: str
    date_display: str
    action_href: str
    sort_date: date
    priority: int


@dataclass(frozen=True)
class ArtisanSidebarBadges:
    """Pending counts displayed as sidebar pills across all /nghe-nhan/* pages."""

    open_rfqs_pending_bid_count: int = 0
    pending_retail_orders_count: int = 0
    pending_bookings_count: int = 0

    def to_href_map(self) -> dict[str, int]:
        return {
            "/nghe-nhan/bao-gia": self.open_rfqs_pending_bid_count,
            "/nghe-nhan/don-hang": self.pending_retail_orders_count,
            "/nghe-nhan/lich-tham-quan": self.pending_bookings_count,
        }


@dataclass(frozen=True)
class ArtisanDashboardSummary:
    """Complete isolated snapshot rendered on GET /nghe-nhan."""

    has_workshop: bool
    workshop_name: str
    published_products_count: int
    total_batches_count: int
    batch_status_counts: dict[str, int]
    order_status_counts: dict[str, int]
    open_rfqs_pending_bid_count: int
    pending_retail_orders_count: int
    pending_bookings_count: int
    missing_profile: MissingProfileFlags
    recent_todos: tuple[ArtisanTodoItem, ...]
    batch_donut_segments: tuple[DonutSegment, ...]
    order_donut_segments: tuple[DonutSegment, ...]
    sidebar_badges: ArtisanSidebarBadges


def build_donut_segments(items: Sequence[tuple[str, int, str]]) -> tuple[DonutSegment, ...]:
    """Compute cumulative SVG stroke-dasharray segments for a circular donut chart."""
    total = sum(max(0, count) for _, count, _ in items)
    if total == 0:
        return tuple(
            DonutSegment(
                key=key,
                count=0,
                pct=0,
                dash_length=0.0,
                dash_gap=round(DONUT_CIRCUMFERENCE, 2),
                dash_offset=0.0,
                color_var=color_var,
            )
            for key, _, color_var in items
        )

    non_zero_count = sum(1 for _, count, _ in items if count > 0)
    accumulated = 0.0
    segments: list[DonutSegment] = []
    for key, raw_count, color_var in items:
        count = max(0, raw_count)
        if count == 0:
            segments.append(
                DonutSegment(
                    key=key,
                    count=0,
                    pct=0,
                    dash_length=0.0,
                    dash_gap=round(DONUT_CIRCUMFERENCE, 2),
                    dash_offset=0.0,
                    color_var=color_var,
                )
            )
            continue
        fraction = count / total
        dash_length = round(fraction * DONUT_CIRCUMFERENCE, 2)
        dash_gap = (
            0.0 if non_zero_count == 1 else round(max(0.0, DONUT_CIRCUMFERENCE - dash_length), 2)
        )
        segments.append(
            DonutSegment(
                key=key,
                count=count,
                pct=round(fraction * 100),
                dash_length=dash_length,
                dash_gap=dash_gap,
                dash_offset=-round(accumulated, 2),
                color_var=color_var,
            )
        )
        accumulated += dash_length
    return tuple(segments)


def build_vertical_bars(items: Sequence[tuple[str, int, str]]) -> tuple[BarMetric, ...]:
    """Compute SVG bar coordinates for a 240x120 vertical column chart."""
    if not items:
        return ()
    baseline_y = 108.0
    max_height = 82.0
    slot_width = 240.0 / len(items)
    bar_width = min(38.0, round(slot_width * 0.62, 2))
    max_value = max((max(0, count) for _, count, _ in items), default=0)

    bars: list[BarMetric] = []
    for index, (key, raw_count, color_var) in enumerate(items):
        count = max(0, raw_count)
        bar_height = 0.0
        if count > 0 and max_value > 0:
            bar_height = max(4.0, round((count / max_value) * max_height, 2))
        bar_x = round(index * slot_width + (slot_width - bar_width) / 2.0, 2)
        bar_y = round(baseline_y - bar_height, 2)
        value_y = round(max(14.0, bar_y - 6.0), 2)
        bars.append(
            BarMetric(
                key=key,
                count=count,
                bar_x=bar_x,
                bar_y=bar_y,
                bar_width=bar_width,
                bar_height=bar_height,
                value_y=value_y,
                color_var=color_var,
            )
        )
    return tuple(bars)


def _to_local_date(value: datetime | date) -> date:
    if isinstance(value, datetime):
        return value.astimezone(VIETNAM_TZ).date() if value.tzinfo is not None else value.date()
    return value


def _open_rfqs_pending_bid_filter(workshop_id: uuid.UUID) -> tuple[ColumnElement[bool], ...]:
    has_active_bid = exists(
        select(RfqBid.id).where(
            RfqBid.rfq_id == Rfq.id,
            RfqBid.workshop_id == workshop_id,
            RfqBid.status == "active",
        )
    )
    return (
        RfqTarget.workshop_id == workshop_id,
        Rfq.status.in_(_OPEN_RFQ_STATUSES),
        ~has_active_bid,
    )


def _count_open_rfqs_pending_bid(db: Session, workshop_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Rfq)
            .join(RfqTarget, RfqTarget.rfq_id == Rfq.id)
            .where(*_open_rfqs_pending_bid_filter(workshop_id))
        )
        or 0
    )


def _count_pending_retail_orders(db: Session, workshop_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(RetailOrder)
            .where(
                RetailOrder.workshop_id == workshop_id,
                RetailOrder.status.in_(_PENDING_ORDER_STATUSES),
            )
        )
        or 0
    )


def _count_pending_bookings(db: Session, workshop_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(VisitBooking)
            .where(
                VisitBooking.workshop_id == workshop_id,
                VisitBooking.status == "pending",
            )
        )
        or 0
    )


def _batch_donut_from_counts(counts: dict[str, int]) -> tuple[DonutSegment, ...]:
    return build_donut_segments(
        (
            ("planned", counts["planned"], "var(--color-cobalt)"),
            ("in_progress", counts["in_progress"], "var(--color-terracotta)"),
            ("completed", counts["completed"], "var(--color-sage)"),
        )
    )


def _order_donut_from_counts(counts: dict[str, int]) -> tuple[DonutSegment, ...]:
    return build_donut_segments(
        (
            ("pending_action", counts["pending_action"], "var(--color-terracotta)"),
            ("in_progress", counts["in_progress"], "var(--color-cobalt)"),
            ("delivered", counts["delivered"], "var(--color-sage)"),
            ("cancelled", counts["cancelled"], "var(--color-ink-muted)"),
        )
    )


def _empty_summary() -> ArtisanDashboardSummary:
    empty_batches = {"planned": 0, "in_progress": 0, "completed": 0}
    empty_orders = {"pending_action": 0, "in_progress": 0, "delivered": 0, "cancelled": 0}
    return ArtisanDashboardSummary(
        has_workshop=False,
        workshop_name="",
        published_products_count=0,
        total_batches_count=0,
        batch_status_counts=empty_batches,
        order_status_counts=empty_orders,
        open_rfqs_pending_bid_count=0,
        pending_retail_orders_count=0,
        pending_bookings_count=0,
        missing_profile=MissingProfileFlags(),
        recent_todos=(),
        batch_donut_segments=_batch_donut_from_counts(empty_batches),
        order_donut_segments=_order_donut_from_counts(empty_orders),
        sidebar_badges=ArtisanSidebarBadges(),
    )


def artisan_sidebar_badges(db: Session, owner_user_id: uuid.UUID) -> ArtisanSidebarBadges:
    """Return pending sidebar badge counts isolated strictly to the owner's workshop."""
    workshop_id = db.scalar(
        select(Workshop.id).where(
            Workshop.owner_user_id == owner_user_id,
            Workshop.is_verified.is_(True),
            Workshop.is_active.is_(True),
        )
    )
    if workshop_id is None:
        return ArtisanSidebarBadges()
    return ArtisanSidebarBadges(
        open_rfqs_pending_bid_count=_count_open_rfqs_pending_bid(db, workshop_id),
        pending_retail_orders_count=_count_pending_retail_orders(db, workshop_id),
        pending_bookings_count=_count_pending_bookings(db, workshop_id),
    )


def _collect_recent_todos(
    db: Session,
    workshop_id: uuid.UUID,
    lang: Lang,
) -> tuple[ArtisanTodoItem, ...]:
    rfq_todos: list[ArtisanTodoItem] = []
    order_todos: list[ArtisanTodoItem] = []
    booking_todos: list[ArtisanTodoItem] = []

    rfqs = db.scalars(
        select(Rfq)
        .join(RfqTarget, RfqTarget.rfq_id == Rfq.id)
        .where(*_open_rfqs_pending_bid_filter(workshop_id))
        .order_by(Rfq.deadline.asc(), Rfq.rfq_code.asc())
        .limit(5)
    ).all()
    for rfq in rfqs:
        rfq_todos.append(
            ArtisanTodoItem(
                kind="rfq",
                code=rfq.rfq_code,
                title=localized_field(rfq, "title", lang),
                date_display=format_date(rfq.deadline, lang),
                action_href="/nghe-nhan/bao-gia",
                sort_date=rfq.deadline,
                priority=0,
            )
        )

    orders = db.scalars(
        select(RetailOrder)
        .where(
            RetailOrder.workshop_id == workshop_id,
            RetailOrder.status.in_(_PENDING_ORDER_STATUSES),
        )
        .order_by(RetailOrder.created_at.asc(), RetailOrder.order_code.asc())
        .limit(5)
    ).all()
    for order in orders:
        local_date = _to_local_date(order.created_at)
        order_todos.append(
            ArtisanTodoItem(
                kind="retail_order",
                code=order.order_code,
                title=order.recipient_name,
                date_display=format_date(local_date, lang),
                action_href="/nghe-nhan/don-hang",
                sort_date=local_date,
                priority=1,
            )
        )

    bookings = db.scalars(
        select(VisitBooking)
        .where(
            VisitBooking.workshop_id == workshop_id,
            VisitBooking.status == "pending",
        )
        .order_by(VisitBooking.visit_date.asc(), VisitBooking.booking_code.asc())
        .limit(5)
    ).all()
    for booking in bookings:
        booking_todos.append(
            ArtisanTodoItem(
                kind="booking",
                code=booking.booking_code,
                title=booking.visitor_name,
                date_display=format_date(booking.visit_date, lang),
                action_href="/nghe-nhan/lich-tham-quan",
                sort_date=booking.visit_date,
                priority=2,
            )
        )

    # Interleave the three urgency-sorted queues so pending orders cannot starve RFQs or visits.
    selected: list[ArtisanTodoItem] = []
    queues = (rfq_todos, order_todos, booking_todos)
    for round_idx in range(5):
        for queue in queues:
            if round_idx < len(queue):
                selected.append(queue[round_idx])
                if len(selected) == 5:
                    return tuple(selected)
    return tuple(selected)


def build_artisan_dashboard(
    db: Session,
    owner_user_id: uuid.UUID,
    lang: Lang,
) -> ArtisanDashboardSummary:
    """Build the isolated KPI, chart, profile reminder, and todo summary for an Artisan."""
    workshop = db.scalar(
        select(Workshop).where(
            Workshop.owner_user_id == owner_user_id,
            Workshop.is_verified.is_(True),
            Workshop.is_active.is_(True),
        )
    )
    if workshop is None:
        return _empty_summary()

    wid = workshop.id
    published_products_count = int(
        db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.workshop_id == wid, Product.is_published.is_(True))
        )
        or 0
    )

    planned_batches, in_progress_batches, completed_batches = db.execute(
        select(
            func.count().filter(ProductionBatch.status == BatchStatus.PREPARING.value),
            func.count().filter(ProductionBatch.status.in_(_IN_PROGRESS_BATCH_STATUSES)),
            func.count().filter(ProductionBatch.status == BatchStatus.COMPLETED.value),
        ).where(ProductionBatch.workshop_id == wid)
    ).one()
    batch_counts = {
        "planned": int(planned_batches),
        "in_progress": int(in_progress_batches),
        "completed": int(completed_batches),
    }

    pending_orders, in_progress_orders, delivered_orders, cancelled_orders = db.execute(
        select(
            func.count().filter(RetailOrder.status.in_(_PENDING_ORDER_STATUSES)),
            func.count().filter(RetailOrder.status.in_(_IN_PROGRESS_ORDER_STATUSES)),
            func.count().filter(RetailOrder.status == RetailOrderStatus.DELIVERED.value),
            func.count().filter(RetailOrder.status == RetailOrderStatus.CANCELLED.value),
        ).where(RetailOrder.workshop_id == wid)
    ).one()
    order_counts = {
        "pending_action": int(pending_orders),
        "in_progress": int(in_progress_orders),
        "delivered": int(delivered_orders),
        "cancelled": int(cancelled_orders),
    }

    open_rfqs_count = _count_open_rfqs_pending_bid(db, wid)
    pending_bookings_count = _count_pending_bookings(db, wid)
    cert_count = int(
        db.scalar(
            select(func.count())
            .select_from(WorkshopMedia)
            .where(
                WorkshopMedia.workshop_id == wid,
                WorkshopMedia.kind == WorkshopMediaKind.CERTIFICATE.value,
            )
        )
        or 0
    )
    missing_profile = MissingProfileFlags(
        missing_vietqr=not workshop.supports_vietqr,
        missing_certificate=cert_count == 0,
    )
    badges = ArtisanSidebarBadges(
        open_rfqs_pending_bid_count=open_rfqs_count,
        pending_retail_orders_count=order_counts["pending_action"],
        pending_bookings_count=pending_bookings_count,
    )

    return ArtisanDashboardSummary(
        has_workshop=True,
        workshop_name=localized_field(workshop, "name", lang),
        published_products_count=published_products_count,
        total_batches_count=sum(batch_counts.values()),
        batch_status_counts=batch_counts,
        order_status_counts=order_counts,
        open_rfqs_pending_bid_count=open_rfqs_count,
        pending_retail_orders_count=order_counts["pending_action"],
        pending_bookings_count=pending_bookings_count,
        missing_profile=missing_profile,
        recent_todos=_collect_recent_todos(db, wid, lang),
        batch_donut_segments=_batch_donut_from_counts(batch_counts),
        order_donut_segments=_order_donut_from_counts(order_counts),
        sidebar_badges=badges,
    )
