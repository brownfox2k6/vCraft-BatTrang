"""Workshop visit booking contracts for visitors, buyers and artisans."""

import re
from datetime import UTC, date, datetime
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from app.models.auth import User, UserRole
from app.routers.guards import ApiGuardError
from app.services.auth_service import AuthenticatedUser
from tests.conftest import ClientFactory
from tests.test_public_workshops import _seed_workshop_catalog
from tests.test_rfq_buyer_lifecycle import login, seed_user

NOW = datetime(2026, 12, 31, 17, tzinfo=UTC)  # January 1 in Vietnam.
VISIT = {
    "visitor_name": "Mai Anh",
    "visitor_phone": "0912345678",
    "visitor_email": "visitor@example.com",
    "visit_date": "2027-01-01",
    "time_slot": "morning",
    "guest_count": 3,
    "notes": "First pottery visit",
}


def test_unit_visit_window_and_input_limits() -> None:
    from app.services.visit_booking_service import VisitRequest, visit_window

    assert visit_window(NOW) == (date(2027, 1, 1), date(2027, 4, 1))
    for day, count in (("2027-01-01", 1), ("2027-04-01", 50)):
        item = VisitRequest.model_validate({**VISIT, "visit_date": day, "guest_count": count})
        item.check_date(NOW)
    for day in ("2026-12-31", "2027-04-02"):
        with pytest.raises(ApiGuardError) as exc:
            VisitRequest.model_validate({**VISIT, "visit_date": day}).check_date(NOW)
        assert exc.value.status_code == 422
    for change in (
        {"guest_count": 0},
        {"guest_count": 51},
        {"visitor_phone": "1234567"},
        {"visitor_phone": "1234567890123456"},
        {"visitor_phone": "0912abcd"},
        {"visitor_name": " "},
        {"notes": "a" * 501},
        {"time_slot": "evening"},
        {"visitor_email": "bad"},
        {"status": "confirmed"},
    ):
        with pytest.raises(ValidationError):
            VisitRequest.model_validate({**VISIT, **change})


def test_unit_only_open_visits_allow_artisan_decisions() -> None:
    from app.services.visit_booking_service import VisitDecision

    valid = {
        ("pending", "confirmed"),
        ("pending", "cancelled"),
        ("confirmed", "completed"),
        ("confirmed", "cancelled"),
    }
    states = ("pending", "confirmed", "completed", "cancelled")
    for current in states:
        for target in states:
            decision = VisitDecision.model_validate({"status": target, "artisan_note": "Gate 2"})
            if (current, target) in valid:
                decision.check_transition(current)
            else:
                with pytest.raises(ApiGuardError) as exc:
                    decision.check_transition(current)
                assert exc.value.status_code == 409
    with pytest.raises(ValidationError):
        VisitDecision(status="confirmed", artisan_note="x" * 501)


def test_unit_ticket_only_reveals_contacts_to_the_buyer_owner_and_admin() -> None:
    from app.models.visit_booking import VisitBooking
    from app.services.visit_booking_service import ticket_contact

    def user(role: UserRole) -> AuthenticatedUser:
        return AuthenticatedUser(id=uuid4(), role=role, email="reader@example.com", full_name="An")

    buyer, owner = user(UserRole.BUYER), user(UserRole.ARTISAN)
    row = VisitBooking(
        buyer_user_id=buyer.id, visitor_phone="0912345678", visitor_email="visitor@example.com"
    )
    for viewer in (buyer, owner, user(UserRole.ADMIN)):
        assert ticket_contact(row, owner.id, viewer) == ("0912345678", "visitor@example.com")
    for other in (None, user(UserRole.BUYER), user(UserRole.ARTISAN)):
        assert ticket_contact(row, owner.id, other) == ("091***678", "v***@e***")
    row.buyer_user_id = None
    row.visitor_email = None
    assert ticket_contact(row, owner.id, None) == ("091***678", None)


def test_unit_checkin_qr_is_a_square_png() -> None:
    from app.services.visit_booking_service import checkin_qr

    with Image.open(BytesIO(checkin_qr("https://example.com", "TV-2027-ABCD"))) as image:
        assert image.format == "PNG"
        assert image.width == image.height and image.width >= 200
        image.verify()


OWNER = "hung.menlam@battrang.vn"
MANAGE = "/api/artisan/bookings"
PAGE = "/nghe-nhan/lich-tham-quan"


def artisan(client: TestClient, email: str = OWNER) -> None:
    assert (
        client.post(
            "/api/auth/login", json={"email": email, "password": "ValidPassword1"}
        ).status_code
        == 200
    )


def book(client: TestClient, slug: str) -> str:
    response = client.post(f"/api/workshops/{slug}/bookings", json=VISIT)
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    code = data["booking_code"]
    assert isinstance(code, str) and re.fullmatch(r"TV-2027-[A-Z0-9]{4}", code)
    assert data == {"booking_code": code, "status": "pending", "ticket_url": f"/dat-lich/{code}"}
    qr = client.get(f"/api/bookings/{code}/qr")
    assert qr.status_code == 200 and qr.headers["content-type"] == "image/png"
    with Image.open(BytesIO(qr.content)) as image:
        assert image.format == "PNG"
        image.verify()
    return code


def test_booking_validation_and_workshop_access(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    catalog = _seed_workshop_catalog(clean_auth_db)
    url = f"/api/workshops/{catalog.open_exp_slug}/bookings"
    with make_client(auto_csrf=False) as guest:
        assert guest.post(url, json=VISIT).status_code == 403
    with make_client(clock=lambda: NOW) as guest:
        for change in (
            {"visit_date": "2026-12-31"},
            {"visit_date": "2027-04-02"},
            {"guest_count": 0},
            {"guest_count": 51},
            {"visitor_phone": "invalid"},
            {"buyer_user_id": str(uuid4())},
        ):
            assert guest.post(url, json={**VISIT, **change}).status_code == 422
        for slug in (
            catalog.locked_slug,
            catalog.unverified_slug,
            catalog.fallback_slug,
            "missing",
        ):
            assert guest.post(f"/api/workshops/{slug}/bookings", json=VISIT).status_code == 404
        engine = create_engine(clean_auth_db)
        try:
            with Session(engine) as db:
                db.execute(update(User).where(User.email == OWNER).values(is_active=False))
                db.commit()
        finally:
            engine.dispose()
        assert guest.post(url, json=VISIT).status_code == 404


def test_booking_ticket_and_privacy(make_client: ClientFactory, clean_auth_db: str) -> None:
    slug = _seed_workshop_catalog(clean_auth_db).open_exp_slug
    seed_user(clean_auth_db, "buyer@example.com")
    seed_user(clean_auth_db, "board@example.com", UserRole.ADMIN)
    with make_client(clock=lambda: NOW) as guest, make_client(clock=lambda: NOW) as buyer:
        login(buyer, "buyer@example.com")
        first = book(guest, slug)
        code = book(buyer, slug)
        assert code != first
        path = f"/dat-lich/{code}"
        for client, key in ((guest, code), (buyer, first)):
            ticket = client.get(f"/dat-lich/{key}")
            assert ticket.status_code == 200
            assert ticket.headers["cache-control"] == "private, no-store"
            assert "Cookie" in ticket.headers["vary"]
            assert "091***678" in ticket.text and "v***@e***" in ticket.text
            assert "0912345678" not in ticket.text and "visitor@example.com" not in ticket.text
            assert "First pottery visit" not in ticket.text
            assert (
                f"/ban-do?workshop={slug}" in ticket.text
                and f"/api/bookings/{key}/qr" in ticket.text
            )
        assert "0912345678" in buyer.get(path).text
        assert guest.get("/dat-lich/invalid").status_code == 404
        assert guest.get("/api/bookings/invalid/qr").status_code == 404
        assert guest.get(MANAGE).status_code == 401
        assert buyer.get(MANAGE).status_code == 403
        assert buyer.get(PAGE).status_code == 403
        login(guest, "board@example.com")
        assert "visitor@example.com" in guest.get(path).text
        logs = guest.get("/api/admin/audit-logs?action=visit.booked").json()["data"]
        assert len(logs) == 2 and sum(log["actor_user_id"] is None for log in logs) == 1
        assert "0912345678" not in str(logs)


def test_artisan_ownership_status_and_audit(make_client: ClientFactory, clean_auth_db: str) -> None:
    slug = _seed_workshop_catalog(clean_auth_db).open_exp_slug
    seed_user(clean_auth_db, "board@example.com", UserRole.ADMIN)
    with make_client(clock=lambda: NOW) as owner, make_client(clock=lambda: NOW) as other:
        code = book(owner, slug)
        path = f"/dat-lich/{code}"
        artisan(owner)
        artisan(other, "mai.menran@battrang.vn")
        assert owner.post(f"/api/workshops/{slug}/bookings", json=VISIT).status_code == 403
        assert "0912345678" in owner.get(path).text
        rows = owner.get(MANAGE + "?status=pending").json()["data"]
        assert len(rows) == 1 and rows[0]["visitor_phone"] == "0912345678"
        url = f"{MANAGE}/{rows[0]['id']}"
        assert other.get(MANAGE + "?status=all").json()["data"] == []
        assert code not in other.get(PAGE).text
        assert other.patch(url, json={"status": "confirmed"}).status_code == 404
        assert "0912345678" not in other.get(path).text
        assert owner.patch(url, json={"status": "completed"}).status_code == 409
        assert (
            owner.patch(url, json={"status": "confirmed", "artisan_note": "Gate 2"}).status_code
            == 200
        )
        assert "Gate 2" in owner.get(path).text
        assert owner.get(MANAGE + "?status=pending").json()["data"] == []
        assert code in owner.get(PAGE + "?status=confirmed").text
        assert owner.patch(url, json={"status": "completed"}).status_code == 200
        assert owner.patch(url, json={"status": "pending"}).status_code == 409
        assert owner.get(MANAGE + "?status=completed").json()["data"][0]["artisan_note"] == "Gate 2"
    with make_client(clock=lambda: NOW) as board:
        login(board, "board@example.com")
        logs = board.get("/api/admin/audit-logs?action=visit.status_changed").json()["data"]
        assert len(logs) == 2 and {log["details"]["status"] for log in logs} == {
            "confirmed",
            "completed",
        }


def test_workshop_booking_form_and_cancellation(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    catalog = _seed_workshop_catalog(clean_auth_db)
    seed_user(clean_auth_db, "buyer@example.com")
    with make_client(clock=lambda: NOW) as buyer, make_client(clock=lambda: NOW) as owner:
        url = "/xuong/" + catalog.open_exp_slug
        assert 'id="dat-lich-trai-nghiem"' not in buyer.get("/xuong/" + catalog.fallback_slug).text
        assert 'id="dat-lich-trai-nghiem"' in buyer.get(url).text
        assert "data-label-book" in buyer.get("/ban-do").text
        login(buyer, "buyer@example.com")
        form = buyer.get(url).text
        assert 'value="RFQ Test"' in form and 'value="buyer@example.com"' in form
        assert 'min="2027-01-01"' in form and 'max="2027-04-01"' in form
        artisan(owner)
        for confirm in (False, True):
            code = book(buyer, catalog.open_exp_slug)
            row = owner.get(MANAGE).json()["data"][0]
            endpoint = f"{MANAGE}/{row['id']}"
            assert buyer.patch(endpoint, json={"status": "cancelled"}).status_code == 403
            if confirm:
                assert owner.patch(endpoint, json={"status": "confirmed"}).status_code == 200
            assert (
                owner.patch(
                    endpoint, json={"status": "cancelled", "artisan_note": "Closed"}
                ).status_code
                == 200
            )
            assert owner.patch(endpoint, json={"status": "confirmed"}).status_code == 409
            assert code in owner.get(PAGE + "?status=cancelled").text
            assert "Closed" in buyer.get("/dat-lich/" + code).text
