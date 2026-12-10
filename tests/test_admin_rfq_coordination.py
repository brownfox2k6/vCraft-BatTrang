"""Integration tests for the Management Board's RFQ coordination workspace."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.models.auth import UserRole
from tests.conftest import ClientFactory
from tests.test_artisan_rfq_bids import OFFER, Inbox, inbox
from tests.test_rfq_buyer_lifecycle import login, seed_user

coordination_inbox = inbox


@pytest.fixture
def admin(coordination_inbox: Inbox, make_client: ClientFactory) -> Iterator[TestClient]:
    seed_user(coordination_inbox.db_url, "coordination@example.com", UserRole.ADMIN)
    with make_client() as client:
        login(client, "coordination@example.com")
        yield client


def test_adjustments_serialize_and_preserve_buyer_acceptance(
    coordination_inbox: Inbox, admin: TestClient, make_client: ClientFactory
) -> None:
    rfq = coordination_inbox
    url = f"/api/admin/rfqs/{rfq.code}/allocations"
    a, b = [shop.post(rfq.bids, json=OFFER).json()["data"] for shop in (rfq.a, rfq.b)]
    choices = [{"bid_id": item["my_bid"]["id"], "quantity": 40} for item in (a, b)]
    plan = {"expected_version": b["version"], "allocations": choices}
    for client in (rfq.a, rfq.buyer):
        assert client.patch(url, json=plan).status_code == 403
    with make_client(auto_csrf=False) as client:
        client.cookies.update(admin.cookies)
        assert client.patch(url, json=plan).status_code == 403
    for lines in (
        [choices[0], choices[0]],
        [choices[0]],
        [{**choices[0], "quantity": 60}, {**choices[1], "quantity": 20}],
    ):
        assert admin.patch(url, json={**plan, "allocations": lines}).status_code == 422
    barrier = Barrier(2)

    def adjust(client: TestClient) -> int:
        barrier.wait(timeout=10)
        return client.patch(url, json=plan).status_code

    with make_client() as peer, ThreadPoolExecutor(max_workers=2) as pool:
        peer.cookies.update(admin.cookies)
        futures = [pool.submit(adjust, client) for client in (admin, peer)]
        assert sorted(f.result() for f in futures) == [200, 409]
    assert rfq.a.get("/api/artisan/rfq-allocations").json()["data"] == []
    latest = rfq.buyer.get(f"/api/rfqs/{rfq.code}").json()["data"]
    assert latest["status"] == "bidding" and latest["version"] == b["version"] + 1
    accepted = rfq.buyer.post(
        f"/api/rfqs/{rfq.code}/accept",
        json={
            "expected_version": latest["version"],
            "allocations": [
                {**line, "quantity": qty, "expected_bid_version": 1}
                for line, qty in zip(choices, (30, 50), strict=True)
            ],
        },
    )
    assert accepted.is_success, accepted.text
    result = admin.patch(url, json={**plan, "expected_version": accepted.json()["data"]["version"]})
    assert result.is_success, result.text
    awards = rfq.a.get("/api/artisan/rfq-allocations").json()["data"]
    assert awards[0]["allocated_quantity"] == 40
    assert rfq.a.post(f"/api/artisan/rfq-allocations/{awards[0]['id']}/start-production").is_success
    locked = admin.patch(
        url, json={**plan, "expected_version": result.json()["data"]["version"] + 1}
    )
    assert (
        locked.status_code == 409
        and locked.json()["error"]["code"] == "ALLOCATION_LOCKED_IN_PRODUCTION"
    )
    assert (
        len(admin.get("/api/admin/audit-logs?action=rfq.allocation_adjusted").json()["data"]) == 2
    )


def test_provisional_plan_survives_notes_but_cannot_exceed_revised_offer(
    coordination_inbox: Inbox, admin: TestClient
) -> None:
    rfq = coordination_inbox
    page = f"/quan-tri/dieu-phoi/{rfq.code}"
    bid = rfq.a.post(rfq.bids, json={**OFFER, "max_quantity": 80}).json()["data"]
    url = f"/api/admin/rfqs/{rfq.code}/allocations"
    plan = {
        "expected_version": bid["version"],
        "allocations": [{"bid_id": bid["my_bid"]["id"], "quantity": 80}],
    }
    assert admin.patch(url, json=plan).is_success
    assert rfq.a.patch(rfq.bids, json={"notes_vi": "Giao buổi sáng"}).is_success
    assert "100%" in admin.get(page).text
    assert rfq.a.patch(rfq.bids, json={"max_quantity": 75}).is_success
    assert "100%" not in admin.get(page).text


def test_coordination_workspace_shows_live_allocations(
    coordination_inbox: Inbox, admin: TestClient
) -> None:
    rfq = coordination_inbox
    page = f"/quan-tri/dieu-phoi/{rfq.code}"
    posted = admin.post(
        "/api/admin/news",
        json={
            "title_vi": "Lịch vận hành lò",
            "content_vi": "Lịch vận hành tuần này.",
            "category": "event",
            "visibility": "internal",
        },
    )
    assert posted.is_success
    for client in (rfq.a, rfq.buyer):
        assert client.get(page).status_code == 403
    assert admin.get("/quan-tri/dieu-phoi/missing").status_code == 404
    bid = rfq.a.post(rfq.bids, json={**OFFER, "max_quantity": 80}).json()["data"]
    accepted = rfq.buyer.post(
        f"/api/rfqs/{rfq.code}/accept",
        json={
            "expected_version": bid["version"],
            "allocations": [
                {"bid_id": bid["my_bid"]["id"], "quantity": 80, "expected_bid_version": 1}
            ],
        },
    )
    assert accepted.is_success
    assert "data-adjust-form" in admin.get(page).text
    award = rfq.a.get("/api/artisan/rfq-allocations").json()["data"][0]
    endpoint = f"/api/artisan/rfq-allocations/{award['id']}"
    code = rfq.a.post(endpoint + "/start-production").json()["data"]["batch_code"]
    assert rfq.a.patch(
        endpoint + "/progress", json={"stage": "firing", "completed_quantity": 60}
    ).is_success
    admin.cookies.set("vcraft_lang", "en")
    response = admin.get(page)
    assert response.is_success and "no-store" in response.headers["cache-control"]
    html = response.text.replace("\xa0", " ")
    for value in (
        "Production allocation",
        "Recent activity",
        "75%",
        "100%",
        "Firing",
        f"/lo-gom/{code}",
        "started batch",
        "/quan-tri/ho-so-cho-duyet",
        "/quan-tri/tin-cong-dong",
    ):
        assert value in html
    assert "data-adjust-form" not in html
    assert 'href="/quan-tri#dieu-phoi"' in html
    assert 'href="/quan-tri#dieu-phoi"' not in rfq.a.get("/nghe-nhan/bao-gia").text
    assert "Lịch vận hành lò" in html
    assert page in admin.get("/quan-tri").text
    assert rfq.a.patch(
        endpoint + "/progress", json={"stage": "delivered", "completed_quantity": 80}
    ).is_success
    assert "data-adjust-form" not in admin.get(page).text
    assert (
        admin.patch(
            f"/api/admin/rfqs/{rfq.code}/allocations",
            json={
                "expected_version": bid["version"],
                "allocations": [{"bid_id": bid["my_bid"]["id"], "quantity": 80}],
            },
        ).json()["error"]["code"]
        == "ALLOCATION_LOCKED_IN_PRODUCTION"
    )
