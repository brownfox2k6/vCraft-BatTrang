"""Allocation examples and buyer comparison HTTP contracts."""

import re
from datetime import UTC, date, datetime
from uuid import UUID

import pytest

from app.models.auth import UserRole
from app.services.rfq_optimizer import BidInput, optimize_rfq_allocations
from tests.conftest import ClientFactory, MutableClock
from tests.test_artisan_rfq_bids import OFFER, Inbox, inbox
from tests.test_rfq_buyer_lifecycle import login, seed_user

A, B = UUID(int=1), UUID(int=2)
comparison = inbox
BIDS = [BidInput(A, 40_000, 60, 12), BidInput(B, 50_000, 100, 5)]


def test_deadline_uses_vietnam_midnight_and_suppresses_closed_orders() -> None:
    from app.models.rfq import RfqStatus
    from app.services.rfq_comparison import DeliveryWindow

    deadline = date(2027, 1, 5)
    now = datetime(2027, 1, 1, 17, tzinfo=UTC)  # Midnight on January 2 in Vietnam.
    window = DeliveryWindow.for_order(deadline, RfqStatus.BIDDING, now)
    assert window.days_available == 3
    assert window.days_late(3) == 0
    assert window.days_late(5) == 2
    past = DeliveryWindow.for_order(date(2027, 1, 1), RfqStatus.ACCEPTED, now)
    assert past.days_late(5) == 5
    for status in (RfqStatus.CANCELLED, RfqStatus.DELIVERED):
        assert DeliveryWindow.for_order(deadline, status, now).days_late(5) == 0


@pytest.mark.parametrize(
    ("quantity", "fast", "allocation", "cost", "days", "missing"),
    [
        (50, False, {A: 50}, 2_000_000, 12, 0),
        (80, False, {A: 60, B: 20}, 3_400_000, 12, 0),
        (80, True, {B: 80}, 4_000_000, 5, 0),
        (110, True, {B: 100, A: 10}, 5_400_000, 12, 0),
        (170, False, {A: 60, B: 100}, 7_400_000, 12, 10),
    ],
)
def test_automatic_plan(
    quantity: int, fast: bool, allocation: dict[UUID, int], cost: int, days: int, missing: int
) -> None:
    plan = optimize_rfq_allocations(quantity, BIDS, "fastest" if fast else "lowest_cost")
    assert plan.allocations == allocation
    assert (plan.total_cost_vnd, plan.lead_time_days) == (cost, days)
    assert plan.is_sufficient == (missing == 0)
    assert plan.shortfall_quantity == missing


def test_tied_bids_use_workshop_id_regardless_of_input_order() -> None:
    bids = [BidInput(B, 40_000, 60, 12), BIDS[0]]
    assert optimize_rfq_allocations(30, bids).allocations == {A: 30}
    assert optimize_rfq_allocations(30, bids, "fastest").allocations == {A: 30}


def test_manual_allocations_require_matching_capacity_and_exact_quantity() -> None:
    from app.services.rfq_optimizer import validate_and_summarize_manual_allocations

    plan = validate_and_summarize_manual_allocations(80, BIDS, {A: 5, B: 75})
    assert (plan.total_cost_vnd, plan.total_quantity, plan.lead_time_days) == (3_950_000, 80, 12)
    for quantities in ({A: 61, B: 19}, {B: 79}, {B: 81}, {A: -1, B: 81}, {UUID(int=3): 80}):
        with pytest.raises(ValueError):
            validate_and_summarize_manual_allocations(80, BIDS, quantities)


def test_buyer_sees_each_late_offer_but_only_selected_lead_time_in_plan(
    comparison: Inbox, make_client: ClientFactory
) -> None:
    clock = MutableClock(datetime(2099, 5, 26, 17, tzinfo=UTC))
    with make_client(clock=clock) as buyer:
        login(buyer, "orders@example.com")
        page = f"/yeu-cau-bao-gia/{comparison.code}"
        for shop, price, days in ((comparison.a, 100, 9), (comparison.b, 200, 12)):
            assert shop.post(
                comparison.bids,
                json={**OFFER, "max_quantity": 80, "unit_price_vnd": price, "lead_time_days": days},
            ).is_success
        html = buyer.get(page).text.replace("\xa0", " ")
        assert 'data-days-available="5"' in html
        assert html.count("Vượt hạn 4 ngày") == 2
        assert html.count("Vượt hạn 7 ngày") == 1
        assert buyer.post(f"/api/rfqs/{comparison.code}/cancel").is_success
        assert "Vượt hạn" not in buyer.get(page).text.replace("\xa0", " ")


def test_compare_simulation_is_private_and_uses_current_bids(
    comparison: Inbox, make_client: ClientFactory
) -> None:
    from sqlalchemy import create_engine, update

    from app.models.workshop import Workshop

    url = f"/api/rfqs/{comparison.code}/simulate-allocation"
    page = f"/yeu-cau-bao-gia/{comparison.code}"
    assert comparison.a.post(comparison.bids, json={**OFFER, "unit_price_vnd": 40_000}).is_success
    assert comparison.b.post(
        comparison.bids,
        json={
            **OFFER,
            "unit_price_vnd": 50_000,
            "max_quantity": 100,
            "lead_time_days": 3,
            "notes_vi": "Kiln B schedule",
        },
    ).is_success
    for client in (comparison.a, comparison.b):
        assert client.get(page).status_code == client.post(url, json={}).status_code == 403
    with make_client() as other:
        seed_user(comparison.db_url, "other27@example.com")
        login(other, "other27@example.com")
        assert other.get(page).status_code == other.post(url, json={}).status_code == 403
        seed_user(comparison.db_url, "admin27@example.com", UserRole.ADMIN)
        login(other, "admin27@example.com")
        for viewer in (other, comparison.buyer):
            html = viewer.get(page)
            assert html.is_success and "Kiln B schedule" in html.text
            assert "no-store" in html.headers["cache-control"]
            plan = viewer.post(url, json={"mode": "fastest"}).json()["data"]
            assert plan["total_cost_vnd"] == 4_000_000 and plan["is_sufficient"]
    auto = comparison.buyer.post(url, json={}).json()["data"]
    assert auto["total_cost_vnd"] == 3_430_000
    shop = next(k for k, v in auto["allocations"].items() if v == 23)
    manual = [{"workshop_id": shop, "quantity": 80}]
    assert (
        comparison.buyer.post(url, json={"manual_allocations": manual}).json()["data"][
            "total_cost_vnd"
        ]
        == 4_000_000
    )
    for entries in (manual * 2, [], [{"workshop_id": shop, "quantity": 101}]):
        assert comparison.buyer.post(url, json={"manual_allocations": entries}).status_code == 422
    assert comparison.b.delete(comparison.bids).is_success
    assert "Kiln B schedule" not in comparison.buyer.get(page).text
    assert comparison.buyer.post(url, json={}).json()["data"]["shortfall_quantity"] == 23
    engine = create_engine(comparison.db_url)
    with engine.begin() as conn:
        conn.execute(
            update(Workshop).where(Workshop.slug == "xuong-men-lam-hung").values(is_active=False)
        )
    engine.dispose()
    assert "Private kiln schedule A" not in comparison.buyer.get(page).text
    assert comparison.buyer.post(url, json={}).json()["data"]["shortfall_quantity"] == 80


def test_compare_page_uses_standard_container_and_danger_cancel_button(
    comparison: Inbox,
) -> None:
    response = comparison.buyer.get(f"/yeu-cau-bao-gia/{comparison.code}")
    assert response.status_code == 200
    html = response.text

    section_match = re.search(r'<section\b[^>]*id="rfq-compare"[^>]*>', html, flags=re.DOTALL)
    assert section_match is not None
    section_tag = section_match.group(0)
    assert "max-w-7xl" in section_tag
    assert ("max-w-screen-" + "2xl") not in section_tag

    cancel_buttons = [
        btn for btn in re.findall(r"<button\b[^>]*>", html, flags=re.DOTALL) if "data-cancel" in btn
    ]
    assert len(cancel_buttons) == 1
    assert "btn-danger-outline" in cancel_buttons[0]
    assert "btn-secondary" not in cancel_buttons[0]
