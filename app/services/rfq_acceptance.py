"""Accept reviewed workshop terms in a single PostgreSQL transaction."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.rfq import RfqAllocation, RfqBid, RfqStatus
from app.models.workshop import Workshop
from app.routers.guards import ApiGuardError
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_service import RfqView, owned_rfq, rfq_error, view

PositiveInt = Annotated[int, Field(strict=True, gt=0, le=2**31 - 1)]


class AllocationChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bid_id: UUID
    quantity: PositiveInt
    expected_bid_version: PositiveInt


class AcceptPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: PositiveInt
    allocations: list[AllocationChoice] = Field(min_length=1)


def accept_plan(
    db: Session, buyer: AuthenticatedUser, code: str, payload: AcceptPlan, audit: AuditService
) -> RfqView:
    rfq = owned_rfq(db, code, buyer.id, lock=True)
    if rfq.status != RfqStatus.BIDDING or rfq.version != payload.expected_version:
        raise rfq_error(409, "version_conflict")
    bids = db.scalars(
        select(RfqBid).where(RfqBid.rfq_id == rfq.id).order_by(RfqBid.id).with_for_update()
    ).all()
    by_id = {bid.id: bid for bid in bids}
    choices = {line.bid_id: line for line in payload.allocations}
    if (
        len(choices) != len(payload.allocations)
        or not choices.keys() <= by_id.keys()
        or sum(line.quantity for line in choices.values()) != rfq.quantity
    ):
        raise rfq_error(422, "allocation")

    # Hold workshop eligibility stable until the allocations and audit entry commit.
    workshop_ids = [by_id[bid_id].workshop_id for bid_id in choices]
    active = set(
        db.scalars(
            select(Workshop.id)
            .where(Workshop.id.in_(workshop_ids), Workshop.is_active.is_(True))
            .order_by(Workshop.id)
            .with_for_update(read=True)
        )
    )
    allocations: list[RfqAllocation] = []
    for line in choices.values():
        bid = by_id[line.bid_id]
        if (
            bid.status != "active"
            or bid.version != line.expected_bid_version
            or bid.workshop_id not in active
        ):
            raise ApiGuardError(
                status_code=409, code="BID_CHANGED_CONFLICT", message_key="rfq.errors.bid_changed"
            )
        if line.quantity > bid.max_quantity:
            raise rfq_error(422, "allocation")
        allocations.append(
            RfqAllocation(
                rfq_id=rfq.id,
                bid_id=bid.id,
                workshop_id=bid.workshop_id,
                allocated_quantity=line.quantity,
                locked_unit_price_vnd=bid.unit_price_vnd,
                promised_lead_time_days=bid.lead_time_days,
            )
        )

    # The buyer's final choices replace any provisional Management Board plan.
    db.execute(delete(RfqAllocation).where(RfqAllocation.rfq_id == rfq.id))
    db.add_all(allocations)
    for bid in bids:
        if bid.status == "active":
            bid.status = "accepted" if bid.id in choices else "rejected"
            bid.version += 1
    rfq.status = RfqStatus.ACCEPTED
    rfq.version += 1
    audit.record(
        action=AuditAction.RFQ_ACCEPTED,
        actor_user_id=buyer.id,
        actor_email=buyer.email,
        target_type="rfq",
        target_id=str(rfq.id),
        details={
            "rfq_code": code,
            "total_quantity": rfq.quantity,
            "workshop_ids": [str(w) for w in workshop_ids],
            "total_cost_vnd": sum(
                a.locked_unit_price_vnd * a.allocated_quantity for a in allocations
            ),
        },
    )
    result = view(rfq)
    db.commit()
    return result
