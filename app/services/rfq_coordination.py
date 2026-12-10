"""Management Board adjustments to workshop allocations before production."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.rfq import RfqActivityLog, RfqAllocation, RfqBid, RfqStatus
from app.routers.guards import ApiGuardError
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_acceptance import PositiveInt
from app.services.rfq_service import RfqView, get_rfq, rfq_error, view


class AdjustmentLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bid_id: UUID
    quantity: PositiveInt


class Adjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: PositiveInt
    allocations: list[AdjustmentLine] = Field(min_length=1)


def adjust_allocations(
    db: Session, code: str, plan: Adjustment, admin: AuthenticatedUser, audit: AuditService
) -> RfqView:
    rfq = get_rfq(db, code, lock=True)
    existing = {
        row.bid_id: row
        for row in db.scalars(
            select(RfqAllocation)
            .where(RfqAllocation.rfq_id == rfq.id)
            .order_by(RfqAllocation.id)
            .with_for_update()
        )
    }
    if rfq.status in (RfqStatus.IN_PRODUCTION, RfqStatus.DELIVERED) or any(
        row.production_batch_id is not None for row in existing.values()
    ):
        raise ApiGuardError(
            status_code=409,
            code="ALLOCATION_LOCKED_IN_PRODUCTION",
            message_key="coordination.locked",
        )
    if rfq.version != plan.expected_version:
        raise rfq_error(409, "version_conflict")
    if rfq.status not in (RfqStatus.BIDDING, RfqStatus.ACCEPTED):
        raise rfq_error(409, "state")
    bids = {
        bid.id: bid
        for bid in db.scalars(
            select(RfqBid)
            .where(RfqBid.rfq_id == rfq.id, RfqBid.status.in_(("active", "accepted")))
            .order_by(RfqBid.id)
            .with_for_update()
        )
    }
    quantities = {line.bid_id: line.quantity for line in plan.allocations}
    if (
        len(quantities) != len(plan.allocations)
        or sum(quantities.values()) != rfq.quantity
        or any(key not in bids or qty > bids[key].max_quantity for key, qty in quantities.items())
    ):
        raise rfq_error(422, "allocation")

    before = {str(key): row.allocated_quantity for key, row in existing.items()}
    for key, row in existing.items():
        if key not in quantities:
            db.delete(row)
    for key, qty in quantities.items():
        bid = bids[key]
        if key in existing:
            existing[key].allocated_quantity = qty
        else:
            db.add(
                RfqAllocation(
                    rfq_id=rfq.id,
                    workshop_id=bid.workshop_id,
                    bid_id=key,
                    allocated_quantity=qty,
                    locked_unit_price_vnd=bid.unit_price_vnd,
                    promised_lead_time_days=bid.lead_time_days,
                )
            )
    if rfq.status == RfqStatus.ACCEPTED:
        for bid in bids.values():
            status = "accepted" if bid.id in quantities else "active"
            if status != bid.status:
                bid.status = status
                bid.version += 1
    rfq.version += 1
    db.add(
        RfqActivityLog(
            rfq_id=rfq.id,
            actor_user_id=admin.id,
            message_vi=f"Ban Quản lý điều chỉnh phân bổ cho {len(quantities)} xưởng.",
            message_en="The Management Board updated the production allocation.",
        )
    )
    audit.record(
        action=AuditAction.RFQ_ALLOCATION_ADJUSTED,
        actor_user_id=admin.id,
        actor_email=admin.email,
        target_type="rfq",
        target_id=str(rfq.id),
        details={
            "rfq_code": code,
            "version": rfq.version,
            "before": before,
            "after": {str(key): qty for key, qty in quantities.items()},
        },
    )
    result = view(rfq)
    db.commit()
    return result
