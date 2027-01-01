"""Read current workshop offers for buyer comparison and read-only simulations."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.i18n.formatting import VIETNAM_TZ
from app.models.media import MediaAsset
from app.models.rfq import RfqBid, RfqStatus
from app.models.workshop import Workshop
from app.services.rfq_optimizer import (
    BidInput,
    Mode,
    OptimizationPlan,
    optimize_rfq_allocations,
    validate_and_summarize_manual_allocations,
)
from app.services.rfq_service import rfq_error


@dataclass(frozen=True)
class DeliveryWindow:
    days_available: int
    closed: bool

    @classmethod
    def for_order(cls, deadline: date, status: str, now: datetime) -> "DeliveryWindow":
        today = now.astimezone(VIETNAM_TZ).date()
        return cls(
            max(0, (deadline - today).days),
            status in (RfqStatus.DELIVERED, RfqStatus.CANCELLED),
        )

    def days_late(self, lead_time_days: int) -> int:
        return 0 if self.closed else max(0, lead_time_days - self.days_available)


@dataclass(frozen=True)
class WorkshopOffer:
    workshop: Workshop
    bid: RfqBid
    cover_path: str | None

    def terms(self) -> BidInput:
        return BidInput(
            self.workshop.id,
            self.bid.unit_price_vnd,
            self.bid.max_quantity,
            self.bid.lead_time_days,
        )


def current_offers(db: Session, rfq_id: UUID) -> list[WorkshopOffer]:
    rows = db.execute(
        select(Workshop, RfqBid, MediaAsset.medium_path)
        .join(RfqBid, RfqBid.workshop_id == Workshop.id)
        .outerjoin(MediaAsset, MediaAsset.id == Workshop.cover_media_id)
        .where(RfqBid.rfq_id == rfq_id, RfqBid.status == "active", Workshop.is_active.is_(True))
        .order_by(Workshop.name_vi, Workshop.id)
    )
    return [WorkshopOffer(workshop, bid, cover) for workshop, bid, cover in rows]


class ManualAllocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workshop_id: UUID
    quantity: int = Field(strict=True, ge=0, le=2**31 - 1)


class Simulation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode = "lowest_cost"
    manual_allocations: list[ManualAllocation] | None = None

    def calculate(self, required: int, offers: list[WorkshopOffer]) -> OptimizationPlan:
        bids = [offer.terms() for offer in offers]
        if self.manual_allocations is None:
            return optimize_rfq_allocations(required, bids, self.mode)
        quantities = {entry.workshop_id: entry.quantity for entry in self.manual_allocations}
        if len(quantities) != len(self.manual_allocations):
            raise rfq_error(422, "allocation")
        try:
            return validate_and_summarize_manual_allocations(required, bids, quantities)
        except ValueError as exc:
            raise rfq_error(422, "allocation") from exc
