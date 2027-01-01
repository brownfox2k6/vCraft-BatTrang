"""Integration tests for the Management Board's RFQ coordination workspace."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update

from app.models.auth import User, UserRole
from app.models.rfq import Rfq
from app.models.workshop import Workshop
from tests.conftest import ClientFactory, MutableClock
from tests.test_artisan_rfq_bids import OFFER, Inbox, inbox
from tests.test_rfq_buyer_lifecycle import login, seed_user

coordination_inbox = inbox


@pytest.fixture
def admin(coordination_inbox: Inbox, make_client: ClientFactory) -> Iterator[TestClient]:
    seed_user(coordination_inbox.db_url, "coordination@example.com", UserRole.ADMIN)
    with make_client() as client:
        login(client, "coordination@example.com")
        yield client


def test_coordinator_sees_late_bids_at_vietnam_midnight(
    coordination_inbox: Inbox, make_client: ClientFactory
) -> None:
    rfq = coordination_inbox
    assert rfq.a.post(rfq.bids, json=OFFER).is_success
    assert rfq.b.post(rfq.bids, json={**OFFER, "lead_time_days": 5}).is_success
    seed_user(rfq.db_url, "deadlines@example.com", UserRole.ADMIN)
    with make_client(clock=MutableClock(datetime(2099, 5, 26, 17, tzinfo=UTC))) as viewer:
        login(viewer, "deadlines@example.com")
        viewer.cookies.set("vcraft_lang", "en")
        html = viewer.get(f"/quan-tri/dieu-phoi/{rfq.code}").text.replace("\xa0", " ")
        assert html.count("Exceeds deadline") == 1
        assert "Exceeds deadline by 4 days" in html


@pytest.fixture
def shops(coordination_inbox: Inbox) -> dict[str, str]:
    engine = create_engine(coordination_inbox.db_url)
    with engine.connect() as conn:
        result = {slug: str(key) for slug, key in conn.execute(select(Workshop.slug, Workshop.id))}
    engine.dispose()
    return result


def test_invitations_require_admin_csrf_and_open_order(
    coordination_inbox: Inbox, admin: TestClient, make_client: ClientFactory, shops: dict[str, str]
) -> None:
    rfq = coordination_inbox
    url = f"/api/admin/rfqs/{rfq.only_a}/invitations"
    key = shops["xuong-men-ngoc-an"]
    payload = {"workshop_ids": [key]}
    with make_client() as guest:
        assert guest.post(url, json=payload).status_code == 401
    for client in (rfq.a, rfq.buyer):
        assert client.post(url, json=payload).status_code == 403
    with make_client(auto_csrf=False) as client:
        client.cookies.update(admin.cookies)
        assert client.post(url, json=payload).status_code == 403
    for ids in ([], [key] * 51, ["invalid"]):
        assert admin.post(url, json={"workshop_ids": ids}).status_code == 422
    engine = create_engine(rfq.db_url)
    for status in ("draft", "accepted", "in_production", "delivered", "cancelled"):
        with engine.begin() as conn:
            conn.execute(update(Rfq).where(Rfq.rfq_code == rfq.only_a).values(status=status))
        assert admin.post(url, json=payload).status_code == 409
        assert "data-invite-form" not in admin.get(f"/quan-tri/dieu-phoi/{rfq.only_a}").text
    engine.dispose()


def test_invitations_reject_entire_batch_for_ineligible_workshop_or_owner(
    coordination_inbox: Inbox, admin: TestClient, shops: dict[str, str]
) -> None:
    rfq = coordination_inbox
    url = f"/api/admin/rfqs/{rfq.only_a}/invitations"
    engine = create_engine(rfq.db_url)
    inactive = shops["xuong-chua-co-san-pham"]
    with engine.begin() as conn:
        owner = select(Workshop.owner_user_id).where(Workshop.id == UUID(inactive))
        conn.execute(update(User).where(User.id.in_(owner)).values(is_active=False))
    engine.dispose()
    key = shops["xuong-men-ngoc-an"]
    invalid = (inactive, shops["xuong-khoa-detail"], shops["xuong-chua-duyet-detail"], str(uuid4()))
    for bad in invalid:
        response = admin.post(url, json={"workshop_ids": [key, bad]})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "RFQ_TARGETS"
    assert rfq.only_a not in rfq.b.get("/nghe-nhan/bao-gia").text
    assert inactive not in admin.get(f"/quan-tri/dieu-phoi/{rfq.only_a}").text
    assert admin.get("/api/admin/audit-logs?action=rfq.workshops_invited").json()["data"] == []


@pytest.mark.parametrize("bidding", [False, True])
def test_invitation_grants_access_once_with_activity_and_audit(
    coordination_inbox: Inbox, admin: TestClient, shops: dict[str, str], bidding: bool
) -> None:
    rfq = coordination_inbox
    code = rfq.only_a
    url = f"/api/admin/rfqs/{code}/invitations"
    bids = f"/api/rfqs/{code}/bids"
    if bidding:
        assert rfq.a.post(bids, json=OFFER).is_success
    assert code not in rfq.b.get("/nghe-nhan/bao-gia").text
    b = shops["xuong-men-ngoc-an"]
    c = shops["xuong-chua-co-san-pham"]
    payload = {"workshop_ids": [shops["xuong-men-lam-hung"], b, c, b]}
    result = admin.post(url, json=payload).json()["data"]
    assert result["rfq_code"] == code and result["invited_count"] == 2
    assert set(result["invited_workshops"]) == {b, c}
    retry = admin.post(url, json=payload).json()["data"]
    assert retry["invited_count"] == 0 and retry["invited_workshops"] == []
    logs = admin.get("/api/admin/audit-logs?action=rfq.workshops_invited").json()["data"]
    assert len(logs) == 2
    assert {row["details"]["workshop_id"] for row in logs} == {b, c}
    assert all(row["details"]["rfq_code"] == code for row in logs)
    for lang, name in (("vi", "Xưởng Gốm Mới Minh"), ("en", "Minh New Workshop")):
        admin.cookies.set("vcraft_lang", lang)
        html = admin.get(f"/quan-tri/dieu-phoi/{code}").text
        assert html.count("RFQ Test") >= 2 and html.count(name) == 1
        assert "Xưởng Men Ngọc An" in html
    assert code in rfq.b.get("/nghe-nhan/bao-gia").text
    assert rfq.b.post(bids, json=OFFER).is_success


def test_invitation_form_lists_only_remaining_eligible_workshops(
    coordination_inbox: Inbox, admin: TestClient, shops: dict[str, str], make_client: ClientFactory
) -> None:
    rfq = coordination_inbox
    page = f"/quan-tri/dieu-phoi/{rfq.only_a}"
    assert "data-invite-form" not in admin.get(f"/quan-tri/dieu-phoi/{rfq.code}").text
    admin.cookies.set("vcraft_lang", "en")
    html = admin.get(page).text
    assert "data-invite-form" in html
    assert "Minh New Workshop" in html and "Nghệ nhân Trần Thị An" in html
    for slug in ("xuong-khoa-detail", "xuong-chua-duyet-detail", "xuong-men-lam-hung"):
        assert shops[slug] not in html
    barrier = Barrier(2)

    def invite(client: TestClient) -> int:
        barrier.wait(timeout=10)
        response = client.post(
            f"/api/admin/rfqs/{rfq.only_a}/invitations",
            json={"workshop_ids": [shops["xuong-men-ngoc-an"]]},
        )
        return int(response.json()["data"]["invited_count"])

    with make_client() as peer, ThreadPoolExecutor(max_workers=2) as pool:
        peer.cookies.update(admin.cookies)
        futures = [pool.submit(invite, client) for client in (admin, peer)]
        assert sorted(f.result() for f in futures) == [0, 1]
    html = admin.get(page).text
    assert "Minh New Workshop" in html and "Nghệ nhân Trần Thị An" not in html
    assert len(admin.get("/api/admin/audit-logs?action=rfq.workshops_invited").json()["data"]) == 1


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
    assert 'href="/quan-tri/dieu-phoi"' in html
    assert 'href="/quan-tri/dieu-phoi"' not in rfq.a.get("/nghe-nhan/bao-gia").text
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
