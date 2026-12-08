"""Pure allocation of an RFQ quantity across eligible workshop bids."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

Mode = Literal["lowest_cost", "fastest"]


@dataclass(frozen=True)
class BidInput:
    workshop_id: UUID
    unit_price_vnd: int
    max_quantity: int
    lead_time_days: int


@dataclass(frozen=True)
class OptimizationPlan:
    allocations: dict[UUID, int]
    total_quantity: int
    total_cost_vnd: int
    lead_time_days: int
    shortfall_quantity: int
    is_sufficient: bool


def _summarize(
    required: int, bids: Sequence[BidInput], quantities: dict[UUID, int]
) -> OptimizationPlan:
    total = sum(quantities.values())
    cost = sum(b.unit_price_vnd * quantities.get(b.workshop_id, 0) for b in bids)
    days = max((b.lead_time_days for b in bids if quantities.get(b.workshop_id)), default=0)
    return OptimizationPlan(quantities, total, cost, days, required - total, required == total)


def optimize_rfq_allocations(
    required_quantity: int, bids: Sequence[BidInput], mode: Mode = "lowest_cost"
) -> OptimizationPlan:
    def priority(bid: BidInput) -> tuple[int, int, UUID]:
        if mode == "fastest":
            return bid.lead_time_days, bid.unit_price_vnd, bid.workshop_id
        return bid.unit_price_vnd, bid.lead_time_days, bid.workshop_id

    remaining = required_quantity
    quantities: dict[UUID, int] = {}
    for bid in sorted(bids, key=priority):
        if remaining == 0:
            break
        quantities[bid.workshop_id] = min(remaining, bid.max_quantity)
        remaining -= quantities[bid.workshop_id]
    return _summarize(required_quantity, bids, quantities)


def validate_and_summarize_manual_allocations(
    required_quantity: int, bids: Sequence[BidInput], allocations: dict[UUID, int]
) -> OptimizationPlan:
    limits = {b.workshop_id: b.max_quantity for b in bids}
    for workshop_id, qty in allocations.items():
        if workshop_id not in limits or type(qty) is not int or not 0 <= qty <= limits[workshop_id]:
            raise ValueError("Invalid workshop allocation")
    if sum(allocations.values()) != required_quantity:
        raise ValueError("Allocation must match the requested quantity")
    return _summarize(required_quantity, bids, {k: v for k, v in allocations.items() if v})
