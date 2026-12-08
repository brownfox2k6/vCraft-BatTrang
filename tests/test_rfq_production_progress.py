"""Workshop production and delivery of awarded RFQ allocations on PostgreSQL."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.conftest import ClientFactory
from tests.test_admin_news import _news_image
from tests.test_artisan_rfq_bids import OFFER, Inbox, inbox

awarded_inbox = inbox
API = "/api/artisan/rfq-allocations"


@dataclass
class Order:
    inbox: Inbox
    shops: list[TestClient]
    ids: list[str]
    version: int


@pytest.fixture
def order(awarded_inbox: Inbox, make_client: ClientFactory) -> Iterator[Order]:
    rfq = awarded_inbox
    with make_client() as third:
        assert third.post(
            "/api/auth/login",
            json={"email": "detail-empty@battrang.vn", "password": "ValidPassword1"},
        ).is_success
        shops = [rfq.a, rfq.b, third]
        choices = []
        for shop, qty in zip(shops, (20, 30, 30), strict=True):
            response = shop.post(rfq.bids, json=OFFER).json()["data"]
            bid = response["my_bid"]
            choices.append(
                {"bid_id": bid["id"], "quantity": qty, "expected_bid_version": bid["version"]}
            )
        accepted = rfq.buyer.post(
            f"/api/rfqs/{rfq.code}/accept",
            json={"expected_version": response["version"], "allocations": choices},
        ).json()["data"]
        ids = []
        for shop in shops:
            listing = shop.get(API)
            assert listing.status_code == 200
            (allocation,) = listing.json()["data"]
            assert allocation["rfq_code"] == rfq.code and allocation["batch_code"] is None
            ids.append(allocation["id"])
        yield Order(rfq, shops, ids, accepted["version"])


def test_three_workshops_start_and_deliver(order: Order) -> None:
    rfq = order.inbox
    urls = [f"{API}/{key}" for key in order.ids]
    assert rfq.buyer.get(API).status_code == 403
    assert rfq.b.post(urls[0] + "/start-production").status_code == 403
    codes = []
    for client, url in zip(order.shops, urls, strict=True):
        response = client.post(url + "/start-production")
        assert response.is_success, response.text
        item = response.json()["data"]
        assert item["stage"] == "shaping" and item["rfq_status"] == "in_production"
        code = item["batch_code"]
        assert client.get(f"/api/batches/{code}/qr").headers["content-type"] == "image/png"
        assert client.get(f"/lo-gom/{code}").is_success
        assert client.post(url + "/start-production").status_code == 409
        codes.append(code)
    assert len(set(codes)) == 3
    for i, (client, url, qty) in enumerate(zip(order.shops, urls, (20, 30, 30), strict=True)):
        result = client.patch(
            url + "/progress", json={"stage": "delivered", "completed_quantity": qty}
        )
        assert result.is_success, result.text
        current = rfq.buyer.get(f"/api/rfqs/{rfq.code}").json()["data"]
        assert current["status"] == ("delivered" if i == 2 else "in_production")
        assert current["version"] == order.version + (2 if i == 2 else 1)
    page = rfq.buyer.get(f"/yeu-cau-bao-gia/{rfq.code}")
    assert all(f"/lo-gom/{code}" in page.text for code in codes)
    engine = create_engine(rfq.db_url)
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM rfq_activity_logs")) == 6
        assert (
            conn.scalar(text("SELECT count(*) FROM audit_logs WHERE action='rfq.delivered'")) == 1
        )
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM production_batches WHERE batch_type='rfq_order' "
                    "AND status='completed' AND completed_at IS NOT NULL "
                    "AND quantity=completed_quantity"
                )
            )
            == 3
        )
    engine.dispose()


def test_progress_guards_photo_and_concurrent_delivery(
    order: Order, make_client: ClientFactory
) -> None:
    urls = [f"{API}/{key}" for key in order.ids]
    a, b, c = order.shops
    progress = {"stage": "glazing", "completed_quantity": 12}
    assert a.patch(urls[0] + "/progress", json=progress).status_code == 409
    with make_client(auto_csrf=False) as client:
        client.cookies.update(a.cookies)
        assert client.post(urls[0] + "/start-production").status_code == 403

    def begin(pair: tuple[TestClient, str]) -> str:
        client, url = pair
        code = client.post(url + "/start-production").json()["data"]["batch_code"]
        assert isinstance(code, str)
        return code

    with ThreadPoolExecutor(max_workers=3) as pool:
        codes = list(pool.map(begin, zip(order.shops, urls, strict=True)))
    assert len(set(codes)) == 3
    assert b.patch(urls[0] + "/progress", json=progress).status_code == 403
    (batch,) = a.get("/api/artisan/batches").json()["data"]
    batch_url = f"/api/artisan/batches/{batch['id']}"
    assert a.patch(batch_url, json={"completed_quantity": 8}).status_code == 409
    assert a.delete(batch_url).status_code == 409
    assert a.patch(batch_url, json={"title_vi": "Lô men lam", "completed_quantity": 0}).is_success
    for qty, stage in ((21, "firing"), (19, "delivered"), (-1, "shaping")):
        assert (
            a.patch(
                urls[0] + "/progress", json={"stage": stage, "completed_quantity": qty}
            ).status_code
            == 422
        )
    image = a.post(
        "/api/media/upload",
        data={"category": "milestone"},
        files={"files": ("kiln.png", _news_image(), "image/png")},
    ).json()["data"][0]
    progress_with_photo = {
        **progress,
        "milestone_title_vi": "Vẽ cánh sen",
        "milestone_title_en": "Painting lotus petals",
        "milestone_media_id": image["id"],
    }
    assert b.patch(urls[1] + "/progress", json=progress_with_photo).status_code == 403
    assert a.patch(urls[0] + "/progress", json=progress_with_photo).is_success
    trace = a.get(f"/lo-gom/{codes[0]}").text
    assert "Vẽ cánh sen" in trace and image["medium_url"] in trace
    engine = create_engine(order.inbox.db_url)
    with engine.connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM rfq_activity_logs WHERE media_asset_id IS NOT NULL "
                    "AND message_en <> '' AND message_vi <> ''"
                )
            )
            == 1
        )
    engine.dispose()
    assert a.patch(
        urls[0] + "/progress", json={"stage": "delivered", "completed_quantity": 20}
    ).is_success
    barrier = Barrier(2)

    def deliver(pair: tuple[TestClient, str]) -> str:
        client, url = pair
        barrier.wait(timeout=10)
        status = client.patch(
            url + "/progress", json={"stage": "delivered", "completed_quantity": 30}
        ).json()["data"]["rfq_status"]
        assert isinstance(status, str)
        return status

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(deliver, [(b, urls[1]), (c, urls[2])])) == [
            "delivered",
            "in_production",
        ]
