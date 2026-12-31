"""Buyer RFQ lifecycle through the public HTTP interfaces."""

import re
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.models.auth import UserRole
from tests.conftest import ClientFactory
from tests.test_admin_news import _seed_user

DRAFT = {
    "title_vi": "Bộ trà men lam",
    "description_vi": "In logo dưới đáy",
    "quantity": 80,
    "deadline": "2099-06-01",
}


def login(client: TestClient, email: str) -> None:
    assert (
        client.post(
            "/api/auth/login", json={"email": email, "password": "BuyerPassword1"}
        ).status_code
        == 200
    )


def seed_user(url: str, email: str, role: UserRole = UserRole.BUYER) -> None:
    _seed_user(url, email=email, full_name="RFQ Test", password="BuyerPassword1", role=role)


def test_buyer_can_create_edit_and_list_owned_draft(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    seed_user(clean_auth_db, "buyer@example.com")
    with make_client() as buyer:
        login(buyer, "buyer@example.com")
        response = buyer.post("/api/rfqs", json=DRAFT)
        assert response.status_code == 201, response.text
        item = response.json()["data"]
        code = item["rfq_code"]
        assert code.startswith("RFQ-") and item["status"] == "draft" and item["version"] == 1
        updated = buyer.patch(f"/api/rfqs/{code}", json={"quantity": 125})
        assert updated.status_code == 200 and updated.json()["data"]["quantity"] == 125
        assert [r["rfq_code"] for r in buyer.get("/api/rfqs").json()["data"]] == [code]
        assert buyer.post("/api/rfqs", json={**DRAFT, "quantity": 0}).status_code == 422
        assert buyer.patch(f"/api/rfqs/{code}", json={"deadline": "2000-01-01"}).status_code == 422


def test_send_targets_state_and_buyer_isolation(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from app.models.workshop import Workshop
    from tests.test_product_detail import _seed_detail_catalog

    seed_user(clean_auth_db, "owner@example.com")
    seed_user(clean_auth_db, "other@example.com")
    with make_client() as owner, make_client() as other:
        login(owner, "owner@example.com")
        login(other, "other@example.com")
        assert owner.post("/api/rfqs", json={**DRAFT, "action": "send"}).status_code == 422
        assert owner.get("/api/rfqs").json()["data"] == []
        catalog = _seed_detail_catalog(clean_auth_db)
        engine = create_engine(clean_auth_db)
        with Session(engine) as db:
            shops = {s.slug: str(s.id) for s in db.scalars(select(Workshop))}
        engine.dispose()
        selected = [shops[catalog.ws_a_slug]]
        code = owner.post("/api/rfqs", json={**DRAFT, "target_workshop_ids": selected}).json()[
            "data"
        ]["rfq_code"]
        url = f"/api/rfqs/{code}"
        assert other.get("/api/rfqs").json()["data"] == []
        for response in [
            other.get(url),
            other.patch(url, json={"quantity": 1}),
            other.post(url + "/send"),
            other.post(url + "/cancel"),
        ]:
            assert response.status_code == 403
        assert (
            owner.post(
                url + "/send", json={"target_workshop_ids": [shops["xuong-khoa-detail"]]}
            ).status_code
            == 422
        )
        sent = owner.post(url + "/send")
        assert sent.status_code == 200 and sent.json()["data"]["target_workshop_ids"] == selected
        assert sent.json()["data"]["status"] == "sent"
        assert owner.post(url + "/send").status_code == 409
        assert owner.patch(url, json={"quantity": 50}).status_code == 409
        cancelled = owner.post(url + "/cancel").json()["data"]
        assert (
            cancelled["status"] == "cancelled"
            and cancelled["version"] == sent.json()["data"]["version"] + 1
        )
        everyone = owner.post("/api/rfqs", json={**DRAFT, "action": "send"}).json()["data"]
        assert set(everyone["target_workshop_ids"]) == {
            shops[s] for s in (catalog.ws_a_slug, catalog.ws_b_slug, catalog.ws_empty_slug)
        }


def test_logo_access_depends_on_owner_or_sent_invitation(
    make_client: ClientFactory, clean_auth_db: str, tmp_path: Path
) -> None:
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from app.models.workshop import Workshop
    from tests.test_admin_news import _news_image
    from tests.test_product_detail import _seed_detail_catalog

    catalog = _seed_detail_catalog(clean_auth_db)
    engine = create_engine(clean_auth_db)
    with Session(engine) as db:
        workshop_id = str(
            db.scalars(select(Workshop.id).where(Workshop.slug == catalog.ws_a_slug)).one()
        )
    engine.dispose()
    for email, role in [
        ("writer@example.com", UserRole.BUYER),
        ("reader@example.com", UserRole.BUYER),
        ("admin@example.com", UserRole.ADMIN),
    ]:
        seed_user(clean_auth_db, email, role)
    with (
        make_client(rfq_attachment_root=str(tmp_path)) as buyer,
        make_client(rfq_attachment_root=str(tmp_path)) as reader,
    ):
        login(buyer, "writer@example.com")
        code = buyer.post("/api/rfqs", json={**DRAFT, "target_workshop_ids": [workshop_id]}).json()[
            "data"
        ]["rfq_code"]
        url = f"/api/rfqs/{code}/attachment"
        png = _news_image()
        for name, data, mime in [
            ("logo.svg", b"<svg/>", "image/svg+xml"),
            ("wrong.png", b"plain text", "image/png"),
            ("wrong.jpg", png, "image/jpeg"),
            ("empty.pdf", b"%PDF-1.4\n%%EOF", "application/pdf"),
            ("big.pdf", b"%PDF-" + bytes(10 * 1024 * 1024), "application/pdf"),
        ]:
            assert buyer.post(url, files={"file": (name, data, mime)}).status_code in (413, 422)
        for fmt, mime, name in [
            ("PDF", "application/pdf", "logo.pdf"),
            ("JPEG", "image/jpeg", "logo.jpg"),
        ]:
            stream = BytesIO()
            Image.new("RGB", (16, 16)).save(stream, format=fmt)
            assert (
                buyer.post(url, files={"file": (name, stream.getvalue(), mime)}).status_code == 200
            )
            assert buyer.get(url).content == stream.getvalue()
        upload = buyer.post(url, files={"file": ("logo.png", png, "image/png")})
        assert upload.status_code == 200, upload.text
        got = buyer.get(url)
        assert got.content == png and got.headers["content-disposition"].startswith("attachment;")
        assert got.headers["x-content-type-options"] == "nosniff"
        login(reader, "reader@example.com")
        assert reader.get(url).status_code == 403

        assert reader.post(url, files={"file": ("logo.png", png, "image/png")}).status_code == 403
        login(reader, "admin@example.com")
        assert reader.get(url).content == png
        assert reader.post("/api/rfqs", json=DRAFT).status_code == 403
        assert (
            reader.post(
                "/api/auth/login",
                json={"email": "detail-a@battrang.vn", "password": "ValidPassword1"},
            ).status_code
            == 200
        )
        assert reader.post("/api/rfqs", json=DRAFT).status_code == 403
        assert reader.get(url).status_code == 403
        assert buyer.post(f"/api/rfqs/{code}/send").status_code == 200
        assert reader.get(url).content == png
        assert buyer.post(url, files={"file": ("logo.png", png, "image/png")}).status_code == 409
        assert (
            reader.post(
                "/api/auth/login",
                json={"email": "detail-b@battrang.vn", "password": "ValidPassword1"},
            ).status_code
            == 200
        )
        assert reader.get(url).status_code == 403


def test_product_prefill_login_return_and_private_bilingual_pages(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    from urllib.parse import parse_qs, urlsplit

    from tests.test_product_detail import _seed_detail_catalog

    product = _seed_detail_catalog(clean_auth_db)
    target = (
        f"/yeu-cau-bao-gia/tao?product={product.main_slug}"
        f"&workshop={product.ws_a_slug}&category=am-chen"
    )
    seed_user(clean_auth_db, "rfq@example.com")
    seed_user(clean_auth_db, "another@example.com")
    with make_client() as buyer:
        redirect = buyer.get(target, follow_redirects=False)
        assert redirect.status_code == 303
        assert parse_qs(urlsplit(redirect.headers["location"]).query)["next"] == [target]
        login(buyer, "rfq@example.com")
        for lang in ("vi", "en"):
            buyer.cookies.set("vcraft_lang", lang)
            page = buyer.get(target)
            assert page.status_code == 200 and "Cookie" in page.headers["vary"]
            assert 'value="Ấm trà men lam vẽ sen độc bản"' in page.text and " checked" in page.text
            assert 'name="source_product_id"' in page.text and 'name="category_id"' in page.text
        code = buyer.post("/api/rfqs", json=DRAFT).json()["data"]["rfq_code"]
        assert code in buyer.get("/yeu-cau-bao-gia").text
        assert buyer.get(f"/yeu-cau-bao-gia/{code}").status_code == 200
        login(buyer, "another@example.com")
        assert code not in buyer.get("/yeu-cau-bao-gia").text
        assert buyer.get(f"/yeu-cau-bao-gia/{code}").status_code == 403


def test_cancel_state_boundaries_and_audit(make_client: ClientFactory, clean_auth_db: str) -> None:
    from sqlalchemy import create_engine, update

    from app.models.rfq import Rfq

    seed_user(clean_auth_db, "state@example.com")
    seed_user(clean_auth_db, "audit@example.com", UserRole.ADMIN)
    engine = create_engine(clean_auth_db)
    with make_client() as buyer:
        login(buyer, "state@example.com")
        cancelled_codes = []
        for status in ("draft", "bidding", "accepted", "in_production", "delivered"):
            code = buyer.post("/api/rfqs", json=DRAFT).json()["data"]["rfq_code"]
            with engine.begin() as conn:
                conn.execute(update(Rfq).where(Rfq.rfq_code == code).values(status=status))
            result = buyer.post(f"/api/rfqs/{code}/cancel")
            if status in ("draft", "bidding"):
                assert result.status_code == 200 and result.json()["data"]["version"] == 2
                cancelled_codes.append(code)
            else:
                assert result.status_code == 409
                assert buyer.get(f"/api/rfqs/{code}").json()["data"]["status"] == status
        login(buyer, "audit@example.com")
        logs = buyer.get("/api/admin/audit-logs?action=rfq.cancelled").json()["data"]
        assert {entry["details"]["rfq_code"] for entry in logs} == set(cancelled_codes)
    engine.dispose()


def test_rfq_create_and_draft_edit_forms_standardize_required_marks_and_cancel_button(
    make_client: ClientFactory, clean_auth_db: str
) -> None:
    seed_user(clean_auth_db, "formstyle@example.com")
    with make_client() as buyer:
        login(buyer, "formstyle@example.com")

        create_page = buyer.get("/yeu-cau-bao-gia/tao")
        assert create_page.status_code == 200
        create_html = create_page.text
        assert create_html.count('class="form-required"') == 4

        labels = re.findall(r"<label\b[^>]*>.*?</label>", create_html, flags=re.DOTALL)
        for required_field in ("title_vi", "description_vi", "quantity", "deadline"):
            matches = [label for label in labels if f'name="{required_field}"' in label]
            assert len(matches) == 1
            assert "form-required" in matches[0]
        for optional_field in (
            "title_en",
            "description_en",
            "category_id",
            "glaze_requirement",
            "file",
        ):
            matches = [label for label in labels if f'name="{optional_field}"' in label]
            assert len(matches) == 1
            assert "form-required" not in matches[0]

        code = buyer.post("/api/rfqs", json=DRAFT).json()["data"]["rfq_code"]
        edit_page = buyer.get(f"/yeu-cau-bao-gia/{code}?edit=true")
        assert edit_page.status_code == 200
        buttons = re.findall(r"<button\b[^>]*>", edit_page.text, flags=re.DOTALL)

        cancel_buttons = [btn for btn in buttons if "data-cancel" in btn]
        save_buttons = [btn for btn in buttons if 'value="save"' in btn]
        send_buttons = [btn for btn in buttons if 'value="send"' in btn]
        assert len(cancel_buttons) == 1
        assert "btn-danger-outline" in cancel_buttons[0]
        assert "btn-secondary" not in cancel_buttons[0]
        assert len(save_buttons) == 1 and "btn-secondary" in save_buttons[0]
        assert len(send_buttons) == 1 and "btn-primary" in send_buttons[0]
