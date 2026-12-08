"""Integration coverage for sealed artisan bids on invited RFQs."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.models.rfq import Rfq
from app.models.workshop import Workshop
from tests.conftest import ClientFactory
from tests.test_admin_news import _news_image
from tests.test_product_detail import _seed_detail_catalog
from tests.test_rfq_buyer_lifecycle import DRAFT, login, seed_user

API = "/api/artisan/rfqs"
PAGE = "/nghe-nhan/bao-gia"
OFFER = {
    "unit_price_vnd": 128799,
    "max_quantity": 57,
    "lead_time_days": 9,
    "notes_vi": "Private kiln schedule A",
}


@dataclass
class Inbox:
    buyer: TestClient
    a: TestClient
    b: TestClient
    code: str
    only_a: str
    db_url: str

    @property
    def bids(self) -> str:
        return f"/api/rfqs/{self.code}/bids"


@pytest.fixture
def inbox(make_client: ClientFactory, clean_auth_db: str, tmp_path: Path) -> Iterator[Inbox]:
    catalog = _seed_detail_catalog(clean_auth_db)
    seed_user(clean_auth_db, "orders@example.com")
    engine = create_engine(clean_auth_db)
    with Session(engine) as db:
        a_id = str(db.scalars(select(Workshop.id).where(Workshop.slug == catalog.ws_a_slug)).one())
    engine.dispose()
    with ExitStack() as stack:
        buyer, a, b = [
            stack.enter_context(make_client(rfq_attachment_root=str(tmp_path))) for _ in range(3)
        ]
        login(buyer, "orders@example.com")
        for client, email in [(a, "detail-a@battrang.vn"), (b, "detail-b@battrang.vn")]:
            assert (
                client.post(
                    "/api/auth/login", json={"email": email, "password": "ValidPassword1"}
                ).status_code
                == 200
            )
        code = buyer.post("/api/rfqs", json={**DRAFT, "action": "send"}).json()["data"]["rfq_code"]
        only = buyer.post("/api/rfqs", json={**DRAFT, "target_workshop_ids": [a_id]}).json()[
            "data"
        ]["rfq_code"]
        assert (
            buyer.post(
                f"/api/rfqs/{only}/attachment",
                files={"file": ("logo.png", _news_image(), "image/png")},
            ).status_code
            == 200
        )
        assert buyer.post(f"/api/rfqs/{only}/send").status_code == 200
        yield Inbox(buyer, a, b, code, only, clean_auth_db)


def test_inbox_is_routed_and_bids_are_sealed(inbox: Inbox) -> None:
    listing = inbox.b.get(API)
    assert listing.status_code == 200, listing.text
    assert [row["rfq_code"] for row in listing.json()["data"]] == [inbox.code]
    assert listing.json()["data"][0]["my_bid"] is None
    assert inbox.b.post(f"/api/rfqs/{inbox.only_a}/bids", json=OFFER).status_code == 403
    assert inbox.buyer.get(API).status_code == 403
    assert inbox.a.post(inbox.bids, json=OFFER).is_success
    assert inbox.b.post(
        inbox.bids, json={**OFFER, "unit_price_vnd": 999, "notes_vi": "Only workshop B"}
    ).is_success
    for path in (API, PAGE):
        response = inbox.b.get(path)
        assert response.status_code == 200
        assert inbox.only_a not in response.text and "Only workshop B" in response.text
        assert "Private kiln schedule A" not in response.text and "128799" not in response.text
        assert "no-store" in response.headers["cache-control"]
    logo = f"/api/rfqs/{inbox.only_a}/attachment"
    assert logo in inbox.a.get(PAGE).text and inbox.a.get(logo).content == _news_image()
    assert inbox.b.get(logo).status_code == 403


def test_lifecycle_versions_validation_and_audit(inbox: Inbox) -> None:
    from app.models.auth import UserRole

    seed_user(inbox.db_url, "audit26@example.com", UserRole.ADMIN)
    rfq_url = f"/api/rfqs/{inbox.code}"
    initial = inbox.buyer.get(rfq_url).json()["data"]["version"]
    for field in ("unit_price_vnd", "max_quantity", "lead_time_days"):
        assert inbox.a.post(inbox.bids, json={**OFFER, field: 0}).status_code == 422
    assert inbox.buyer.get(rfq_url).json()["data"]["status"] == "sent"
    assert inbox.a.post(inbox.bids, json=OFFER).is_success
    assert inbox.a.patch(inbox.bids, json={"lead_time_days": 12}).is_success
    assert inbox.a.delete(inbox.bids).is_success
    rows = inbox.a.get(API).json()["data"]
    row = next(r for r in rows if r["rfq_code"] == inbox.code)
    assert row["status"] == "bidding" and row["version"] == initial + 3
    bid = row["my_bid"]
    assert bid["version"] == 3 and bid["status"] == "withdrawn"
    assert bid["lead_time_days"] == 12 and bid["unit_price_vnd"] == 128799
    assert inbox.a.post(inbox.bids, json=OFFER).is_success
    assert inbox.buyer.post(rfq_url + "/cancel").is_success
    for response in (
        inbox.a.post(inbox.bids, json=OFFER),
        inbox.a.patch(inbox.bids, json={"max_quantity": 10}),
        inbox.a.delete(inbox.bids),
    ):
        assert response.status_code == 409
    login(inbox.buyer, "audit26@example.com")
    actions = [r["action"] for r in inbox.buyer.get("/api/admin/audit-logs").json()["data"]]
    for action in ("rfq.bid_submitted", "rfq.bid_updated", "rfq.bid_withdrawn"):
        assert action in actions


@pytest.mark.parametrize("field", ["is_verified", "is_active"])
def test_ineligible_invited_workshop_loses_access(inbox: Inbox, field: str) -> None:
    engine = create_engine(inbox.db_url)
    with engine.begin() as connection:
        connection.execute(
            update(Workshop).where(Workshop.slug == "xuong-men-lam-hung").values({field: False})
        )
    engine.dispose()
    for response in (
        inbox.a.get(API),
        inbox.a.get(PAGE),
        inbox.a.post(inbox.bids, json=OFFER),
        inbox.a.get(f"/api/rfqs/{inbox.only_a}/attachment"),
    ):
        assert response.status_code == 403


def test_concurrent_invitations_preserve_both_versions(inbox: Inbox) -> None:
    initial = inbox.buyer.get(f"/api/rfqs/{inbox.code}").json()["data"]["version"]
    barrier = Barrier(2)

    def submit(client: TestClient) -> int:
        barrier.wait(timeout=10)
        return client.post(inbox.bids, json=OFFER).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(200 <= status < 300 for status in pool.map(submit, [inbox.a, inbox.b]))
    assert inbox.buyer.get(f"/api/rfqs/{inbox.code}").json()["data"]["version"] == initial + 2
    engine = create_engine(inbox.db_url)
    with engine.begin() as conn:
        conn.execute(update(Rfq).where(Rfq.rfq_code == inbox.code).values(status="accepted"))
    engine.dispose()
    assert inbox.a.patch(inbox.bids, json={"unit_price_vnd": 1}).status_code == 409
    assert inbox.b.delete(inbox.bids).status_code == 409


def test_closed_requests_reject_changes_and_csrf_is_required(
    inbox: Inbox, make_client: ClientFactory
) -> None:
    assert inbox.buyer.post(inbox.bids, json=OFFER).status_code == 403
    with make_client(auto_csrf=False) as visitor:
        assert visitor.get(API).status_code == 401
        assert visitor.get(PAGE, follow_redirects=False).status_code == 303
        visitor.cookies.update(inbox.a.cookies)
        assert visitor.post(inbox.bids, json=OFFER).status_code == 403
    engine = create_engine(inbox.db_url)
    for status in ("draft", "accepted", "in_production", "delivered", "cancelled"):
        with engine.begin() as conn:
            conn.execute(update(Rfq).where(Rfq.rfq_code == inbox.code).values(status=status))
        for response in (
            inbox.a.post(inbox.bids, json=OFFER),
            inbox.a.patch(inbox.bids, json={"unit_price_vnd": 3}),
            inbox.a.delete(inbox.bids),
        ):
            assert response.status_code == 409
    engine.dispose()
