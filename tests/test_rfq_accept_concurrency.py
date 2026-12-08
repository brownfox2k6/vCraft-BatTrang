"""PostgreSQL integration tests for accepting the exact terms reviewed by a buyer."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.models.auth import UserRole
from tests.conftest import ClientFactory
from tests.test_artisan_rfq_bids import OFFER, Inbox, inbox
from tests.test_rfq_buyer_lifecycle import login, seed_user

quoted = inbox


def reviewed(quoted: Inbox) -> tuple[str, int]:
    result = quoted.a.post(quoted.bids, json={**OFFER, "max_quantity": 80})
    assert result.is_success
    bid_id = result.json()["data"]["my_bid"]["id"]
    other = quoted.b.post(quoted.bids, json=OFFER)
    assert other.is_success
    return bid_id, other.json()["data"]["version"]


def test_two_buyers_sessions_accept_once(quoted: Inbox, make_client: ClientFactory) -> None:
    bid_id, version = reviewed(quoted)
    payload = {
        "expected_version": version,
        "allocations": [{"bid_id": bid_id, "quantity": 80, "expected_bid_version": 1}],
    }
    barrier = Barrier(2)

    def submit(client: TestClient) -> int:
        barrier.wait(timeout=10)
        return client.post(f"/api/rfqs/{quoted.code}/accept", json=payload).status_code

    with make_client() as other_session, ThreadPoolExecutor(max_workers=2) as pool:
        login(other_session, "orders@example.com")
        assert sorted(pool.map(submit, (quoted.buyer, other_session))) == [200, 409]
    row = quoted.buyer.get(f"/api/rfqs/{quoted.code}").json()["data"]
    assert (row["status"], row["version"]) == ("accepted", version + 1)
    engine = create_engine(quoted.db_url)
    with engine.connect() as conn:
        assert conn.execute(
            text(
                "SELECT allocated_quantity, locked_unit_price_vnd, promised_lead_time_days, "
                "stage, completed_quantity FROM rfq_allocations"
            )
        ).all() == [(80, 128799, 9, "pending", 0)]
        assert conn.scalars(text("SELECT status FROM rfq_bids ORDER BY status")).all() == [
            "accepted",
            "rejected",
        ]
        audit = conn.scalars(
            text("SELECT details FROM audit_logs WHERE action='rfq.accepted'")
        ).one()
        assert audit["total_quantity"] == 80 and audit["total_cost_vnd"] == 10_303_920
        assert len(audit["workshop_ids"]) == 1
    engine.dispose()
    assert quoted.a.patch(quoted.bids, json={"unit_price_vnd": 1}).status_code == 409
    assert quoted.a.delete(quoted.bids).status_code == 409


def test_edit_racing_accept_never_locks_an_unseen_price(quoted: Inbox) -> None:
    bid_id, version = reviewed(quoted)
    barrier = Barrier(2)

    def edit() -> int:
        barrier.wait(timeout=10)
        return quoted.a.patch(quoted.bids, json={"unit_price_vnd": 999}).status_code

    def accept() -> int:
        barrier.wait(timeout=10)
        return quoted.buyer.post(
            f"/api/rfqs/{quoted.code}/accept",
            json={
                "expected_version": version,
                "allocations": [{"bid_id": bid_id, "quantity": 80, "expected_bid_version": 1}],
            },
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        edit_result, accept_result = pool.submit(edit), pool.submit(accept)
        edited, accepted = edit_result.result(), accept_result.result()
    assert sorted([edited, accepted]) == [200, 409]
    engine = create_engine(quoted.db_url)
    with engine.connect() as conn:
        prices = conn.scalars(text("SELECT locked_unit_price_vnd FROM rfq_allocations")).all()
        assert prices == ([128799] if accepted == 200 else [])
    engine.dispose()


def test_invalid_or_stale_plan_leaves_no_partial_allocation(
    quoted: Inbox, make_client: ClientFactory
) -> None:
    bid_id, version = reviewed(quoted)
    url = f"/api/rfqs/{quoted.code}/accept"
    line = {"bid_id": bid_id, "quantity": 80, "expected_bid_version": 1}
    payload = {"expected_version": version, "allocations": [line]}
    assert quoted.b.post(url, json=payload).status_code == 403
    with make_client() as other:
        for role in (UserRole.BUYER, UserRole.ADMIN):
            email = f"{role.value}28@example.com"
            seed_user(quoted.db_url, email, role)
            login(other, email)
            assert other.post(url, json=payload).status_code == 403
    with make_client(auto_csrf=False) as no_csrf:
        no_csrf.cookies.update(quoted.buyer.cookies)
        assert no_csrf.post(url, json=payload).status_code == 403
    other_bid = next(
        r for r in quoted.b.get("/api/artisan/rfqs").json()["data"] if r["rfq_code"] == quoted.code
    )["my_bid"]["id"]
    for lines in (
        [],
        [{**line, "quantity": 79}],
        [{**line, "quantity": 40}] * 2,
        [{**line, "quantity": 20}, {**line, "bid_id": other_bid, "quantity": 60}],
    ):
        assert quoted.buyer.post(url, json={**payload, "allocations": lines}).status_code == 422
    change = quoted.a.patch(quoted.bids, json={"unit_price_vnd": 5000}).json()["data"]
    stale = quoted.buyer.post(url, json=payload)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "RFQ_VERSION_CONFLICT"
    stale_bid = quoted.buyer.post(url, json={**payload, "expected_version": change["version"]})
    assert (
        stale_bid.status_code == 409 and stale_bid.json()["error"]["code"] == "BID_CHANGED_CONFLICT"
    )
    engine = create_engine(quoted.db_url)
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM rfq_allocations")) == 0
        assert conn.scalar(text("SELECT count(*) FROM audit_logs WHERE action='rfq.accepted'")) == 0
    engine.dispose()
    assert quoted.buyer.post(
        url,
        json={
            "expected_version": change["version"],
            "allocations": [
                {**line, "expected_bid_version": 2, "quantity": 40},
                {**line, "bid_id": other_bid, "quantity": 40},
            ],
        },
    ).is_success
    page = quoted.buyer.get(f"/yeu-cau-bao-gia/{quoted.code}")
    assert "data-accepted-plan" in page.text and "data-accept " not in page.text


def test_withdrawn_foreign_and_locked_workshop_bids_cannot_be_accepted(quoted: Inbox) -> None:
    bid_id, version = reviewed(quoted)
    url = f"/api/rfqs/{quoted.code}/accept"
    foreign = quoted.a.post(f"/api/rfqs/{quoted.only_a}/bids", json=OFFER).json()["data"]["my_bid"]

    def attempt(selected: str, rfq_version: int, bid_version: int) -> int:
        return quoted.buyer.post(
            url,
            json={
                "expected_version": rfq_version,
                "allocations": [
                    {"bid_id": selected, "quantity": 80, "expected_bid_version": bid_version}
                ],
            },
        ).status_code

    assert attempt(foreign["id"], version, 1) == 422
    withdrawn = quoted.a.delete(quoted.bids).json()["data"]
    assert attempt(bid_id, withdrawn["version"], withdrawn["my_bid"]["version"]) == 409
    active = quoted.a.post(quoted.bids, json={**OFFER, "max_quantity": 80}).json()["data"]
    engine = create_engine(quoted.db_url)
    with engine.begin() as conn:
        conn.execute(text("UPDATE workshops SET is_active=false WHERE slug='xuong-men-lam-hung'"))
    assert attempt(bid_id, active["version"], active["my_bid"]["version"]) == 409
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM rfq_allocations")) == 0
    engine.dispose()
