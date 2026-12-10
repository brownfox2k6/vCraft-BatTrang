"""Live Management Board totals and production progress for submitted RFQs."""

from collections.abc import Sequence

from sqlalchemy import RowMapping, func, select
from sqlalchemy.orm import Session

from app.models.rfq import Rfq, RfqAllocation, RfqStatus
from app.models.workshop import Workshop, WorkshopApplication, WorkshopApplicationStatus

OPEN = (RfqStatus.SENT, RfqStatus.BIDDING, RfqStatus.ACCEPTED, RfqStatus.IN_PRODUCTION)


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
