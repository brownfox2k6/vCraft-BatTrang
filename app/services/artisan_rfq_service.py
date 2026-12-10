"""Invitations and sealed bids scoped to the acting workshop."""

import uuid
from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session, raiseload

from app.models.rfq import Rfq, RfqAllocation, RfqBid, RfqStatus, RfqTarget
from app.models.workshop import Workshop
from app.repositories.workshop_repository import WorkshopRepository
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_service import rfq_error

Price = Annotated[int, Field(gt=0, le=2**63 - 1)]
Count = Annotated[int, Field(gt=0, le=2**31 - 1)]


class BidPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    unit_price_vnd: Price | None = None
    max_quantity: Count | None = None
    lead_time_days: Count | None = None
    notes_vi: str | None = None
    notes_en: str | None = None

    @field_validator("unit_price_vnd", "max_quantity", "lead_time_days", mode="before")
    @classmethod
    def require_integer(cls, value: object) -> object:
        if not (
            type(value) is int or (isinstance(value, str) and value.isascii() and value.isdecimal())
        ):
            raise ValueError("Expected a positive integer")
        return value


class BidTerms(BidPatch):
    unit_price_vnd: Price
    max_quantity: Count
    lead_time_days: Count


class BidView(BidTerms):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: str
    version: int


class Invitation(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    rfq_code: str
    title_vi: str
    title_en: str | None
    description_vi: str
    description_en: str | None
    quantity: int
    deadline: date
    glaze_requirement: str | None
    custom_logo_required: bool
    attachment_filename: str | None
    status: RfqStatus
    version: int
    my_bid: BidView | None = None


def invited_view(rfq: Rfq, bid: RfqBid | None) -> Invitation:
    item = Invitation.model_validate(rfq)
    if bid is not None:
        item.my_bid = BidView.model_validate(bid)
    return item


def eligible_workshop(db: Session, owner_id: uuid.UUID, *, lock: bool = False) -> uuid.UUID | None:
    query = select(Workshop.id).where(
        Workshop.owner_user_id == owner_id, *WorkshopRepository.public_filter()
    )
    return db.scalar(query.with_for_update(read=True) if lock else query)


def list_invitations(db: Session, workshop_id: uuid.UUID) -> list[Invitation]:
    rows = db.execute(
        select(Rfq, RfqBid)
        .select_from(Rfq)
        .join(RfqTarget, RfqTarget.rfq_id == Rfq.id)
        .outerjoin(
            RfqBid, and_(RfqBid.rfq_id == Rfq.id, RfqBid.workshop_id == RfqTarget.workshop_id)
        )
        .where(RfqTarget.workshop_id == workshop_id, Rfq.status != RfqStatus.DRAFT)
        .options(raiseload(Rfq.targets))
        .order_by(Rfq.created_at.desc(), Rfq.rfq_code)
    )
    return [invited_view(row, bid) for row, bid in rows]


def change_bid(
    db: Session, actor: AuthenticatedUser, code: str, payload: BidPatch | None, audit: AuditService
) -> Invitation:
    # Every bid writer, cancellation, and subsequent acceptance serializes on the RFQ.
    rfq = db.scalar(
        select(Rfq).where(Rfq.rfq_code == code).options(raiseload(Rfq.targets)).with_for_update()
    )
    workshop_id = eligible_workshop(db, actor.id, lock=True)
    if workshop_id is None:
        raise rfq_error(403, "forbidden")
    if rfq is None:
        raise rfq_error(404, "missing")
    invitation = db.scalar(
        select(RfqTarget.id)
        .where(RfqTarget.rfq_id == rfq.id, RfqTarget.workshop_id == workshop_id)
        .with_for_update(read=True)
    )
    if invitation is None:
        raise rfq_error(403, "forbidden")
    if rfq.status not in (RfqStatus.SENT, RfqStatus.BIDDING):
        raise rfq_error(409, "state")

    bid = db.scalar(
        select(RfqBid).where(RfqBid.rfq_id == rfq.id, RfqBid.workshop_id == workshop_id)
    )
    if bid is None:
        if not isinstance(payload, BidTerms):
            raise rfq_error(404, "missing")
        bid = RfqBid(
            rfq_id=rfq.id,
            workshop_id=workshop_id,
            **payload.model_dump(),
            status="active",
            version=1,
        )
        db.add(bid)
        action = AuditAction.RFQ_BID_SUBMITTED
    elif payload is None:
        if bid.status != "active":
            raise rfq_error(409, "state")
        bid.status = "withdrawn"
        bid.version += 1
        action = AuditAction.RFQ_BID_WITHDRAWN
    else:
        if bid.status not in ("active", "withdrawn"):
            raise rfq_error(409, "state")
        values = payload.model_dump(exclude_unset=not isinstance(payload, BidTerms))
        if not values:
            raise rfq_error(422, "invalid")
        action = (
            AuditAction.RFQ_BID_SUBMITTED
            if bid.status == "withdrawn"
            else AuditAction.RFQ_BID_UPDATED
        )
        for key, value in values.items():
            setattr(bid, key, value)
        bid.status = "active"
        bid.version += 1

    # Keep a provisional plan only while the selected offers can still fulfil it.
    allocation = db.scalar(select(RfqAllocation).where(RfqAllocation.bid_id == bid.id))
    if allocation is not None:
        if bid.status == "withdrawn" or bid.max_quantity < allocation.allocated_quantity:
            db.execute(delete(RfqAllocation).where(RfqAllocation.rfq_id == rfq.id))
        else:
            allocation.locked_unit_price_vnd = bid.unit_price_vnd
            allocation.promised_lead_time_days = bid.lead_time_days
    rfq.status = RfqStatus.BIDDING
    rfq.version += 1
    db.flush()
    audit.record(
        action=action,
        actor_user_id=actor.id,
        actor_email=actor.email,
        target_type="rfq_bid",
        target_id=str(bid.id),
        details={"rfq_code": code, "bid_version": bid.version, "rfq_version": rfq.version},
    )
    result = invited_view(rfq, bid)
    db.commit()
    return result
