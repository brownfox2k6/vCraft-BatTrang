"""Integration tests for Admin workshop application review workflows (Issue #8)."""

import io
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.audit import AuditLog
from app.models.auth import User, UserRole
from app.models.workshop import (
    Workshop,
    WorkshopApplication,
    WorkshopApplicationStatus,
    WorkshopMedia,
    WorkshopMediaKind,
)
from app.services.audit_service import AuditAction
from tests.conftest import ClientFactory, MutableClock


def _make_png_bytes(size: tuple[int, int] = (240, 180)) -> bytes:
    img = Image.new("RGB", size, color=(30, 78, 121))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _seed_user(
    db_url: str,
    *,
    email: str,
    full_name: str,
    role: UserRole,
    password: str = "ValidPassword1",
    is_active: bool = True,
) -> uuid.UUID:
    hasher = Argon2PasswordHasher()
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            user = User(
                email=email,
                full_name=full_name,
                password_hash=hasher.hash(password),
                role=role.value,
                is_active=is_active,
            )
            db.add(user)
            db.commit()
            return user.id
    finally:
        engine.dispose()


def _login(client: TestClient, *, email: str, password: str = "ValidPassword1") -> None:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text


def _submit_application(
    client: TestClient,
    *,
    email: str,
    artisan_name: str = "Nghệ nhân Trần Hùng",
    name_vi: str = "Xưởng Gốm Men Lam Cổ",
    name_en: str = "Heritage Cobalt Workshop",
    password: str = "ArtisanPassword1",
) -> dict[str, object]:
    ws_upload = client.post(
        "/api/workshop-applications/media",
        data={"category": "workshop"},
        files=[
            ("files", ("workshop-1.png", _make_png_bytes((320, 240)), "image/png")),
            ("files", ("workshop-2.png", _make_png_bytes((280, 210)), "image/png")),
        ],
    )
    assert ws_upload.status_code == 201, ws_upload.text
    cert_upload = client.post(
        "/api/workshop-applications/media",
        data={"category": "certificate"},
        files=[("files", ("cert-1.png", _make_png_bytes((300, 220)), "image/png"))],
    )
    assert cert_upload.status_code == 201, cert_upload.text

    ws_ids = [item["id"] for item in ws_upload.json()["data"]]
    cert_ids = [item["id"] for item in cert_upload.json()["data"]]

    submit_resp = client.post(
        "/api/workshop-applications",
        json={
            "artisan_name": artisan_name,
            "email": email,
            "phone": "0912345678",
            "password": password,
            "name_vi": name_vi,
            "name_en": name_en,
            "tagline_vi": "Gìn giữ men lam truyền thống bốn đời",
            "tagline_en": "Four generations of hand-painted cobalt glaze",
            "address_vi": "Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
            "address_en": "Hamlet 3, Bát Tràng Commune, Hanoi",
            "history_vi": "Gia đình làm gốm từ năm 1952 với lò bầu truyền thống.",
            "history_en": "Family ceramic craft heritage since 1952.",
            "opening_hours": "08:00 - 17:30",
            "is_open_now": True,
            "has_experience": True,
            "experience_desc_vi": "Trải nghiệm vuốt gốm bàn xoay cùng nghệ nhân.",
            "experience_desc_en": "Hands-on wheel throwing with our master artisan.",
            "latitude": 20.9772,
            "longitude": 105.9154,
            "workshop_media_ids": ws_ids,
            "certificate_media_ids": cert_ids,
        },
    )
    assert submit_resp.status_code == 201, submit_resp.text
    return dict(submit_resp.json()["data"])


def test_list_workshop_applications_enforces_rbac_status_filter_counts_and_media_urls(
    make_client: ClientFactory,
    clean_auth_db: str,
    tmp_path: Path,
) -> None:
    admin_id = _seed_user(
        clean_auth_db,
        email="admin@battrang.vn",
        full_name="Ban Quản Lý",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="buyer@battrang.vn",
        full_name="Khách Hàng",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="artisan-active@battrang.vn",
        full_name="Nghệ nhân An",
        role=UserRole.ARTISAN,
        password="ArtisanPassword1",
    )

    _seed_user(
        clean_auth_db,
        email="artisan-role@battrang.vn",
        full_name="Nghệ nhân Vai trò",
        role=UserRole.ARTISAN,
        password="ArtisanPassword1",
    )

    clock = MutableClock()
    with make_client(media_root=str(tmp_path), clock=clock) as public_client:
        pending_app = _submit_application(
            public_client,
            email="pending-ws@battrang.vn",
            name_vi="Xưởng Gốm Chờ Duyệt",
        )
        clock.advance(minutes=1)
        approved_app = _submit_application(
            public_client,
            email="approved-ws@battrang.vn",
            name_vi="Xưởng Gốm Đã Duyệt",
        )
        clock.advance(minutes=1)
        rejected_app = _submit_application(
            public_client,
            email="rejected-ws@battrang.vn",
            name_vi="Xưởng Gốm Từ Chối",
        )

    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            approved_row = db.scalar(
                select(WorkshopApplication).where(
                    WorkshopApplication.id == uuid.UUID(str(approved_app["id"]))
                )
            )
            rejected_row = db.scalar(
                select(WorkshopApplication).where(
                    WorkshopApplication.id == uuid.UUID(str(rejected_app["id"]))
                )
            )
            assert approved_row is not None and rejected_row is not None
            approved_row.status = WorkshopApplicationStatus.APPROVED.value
            approved_row.reviewed_by = admin_id
            approved_row.reviewed_at = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
            rejected_row.status = WorkshopApplicationStatus.REJECTED.value
            rejected_row.rejection_reason = "Thiếu giấy xác nhận hộ kinh doanh."
            rejected_row.reviewed_by = admin_id
            rejected_row.reviewed_at = datetime(2026, 11, 28, 11, 0, tzinfo=UTC)
            db.commit()
    finally:
        engine.dispose()

    with make_client(media_root=str(tmp_path)) as anon_client:
        unauth = anon_client.get("/api/admin/workshop-applications")
        assert unauth.status_code == 401
        assert unauth.json()["error"]["code"] == "UNAUTHENTICATED"

    with make_client(media_root=str(tmp_path)) as buyer_client:
        _login(buyer_client, email="buyer@battrang.vn", password="BuyerPassword1")
        forbidden_buyer = buyer_client.get("/api/admin/workshop-applications")
        assert forbidden_buyer.status_code == 403
        assert forbidden_buyer.json()["error"]["code"] == "FORBIDDEN"

    with make_client(media_root=str(tmp_path)) as artisan_client:
        _login(artisan_client, email="artisan-active@battrang.vn", password="ArtisanPassword1")
        forbidden_artisan = artisan_client.get("/api/admin/workshop-applications")
        assert forbidden_artisan.status_code == 403
        assert forbidden_artisan.json()["error"]["code"] == "FORBIDDEN"

    with make_client(media_root=str(tmp_path)) as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")

        for bad_status in ("", "unknown"):
            invalid_status = admin_client.get(
                f"/api/admin/workshop-applications?status={bad_status}"
            )
            assert invalid_status.status_code == 422
            assert invalid_status.json()["error"]["code"] == "VALIDATION_ERROR"

        pending_resp = admin_client.get("/api/admin/workshop-applications?status=pending")
        assert pending_resp.status_code == 200
        body = pending_resp.json()
        assert body["error"] is None
        assert body["meta"]["counts"] == {
            "pending": 1,
            "approved": 1,
            "rejected": 1,
            "all": 3,
        }
        assert len(body["data"]) == 1
        item = body["data"][0]
        assert item["id"] == pending_app["id"]
        assert item["email"] == "pending-ws@battrang.vn"
        assert len(item["workshop_media"]) == 2
        assert len(item["certificate_media"]) == 1
        for media in [*item["workshop_media"], *item["certificate_media"]]:
            assert media["thumb_url"].endswith("/thumb.webp")
            assert media["medium_url"].endswith("/medium.webp")
            assert media["large_url"].endswith("/large.webp")

        approved_resp = admin_client.get("/api/admin/workshop-applications?status=approved")
        assert approved_resp.status_code == 200
        assert [row["id"] for row in approved_resp.json()["data"]] == [approved_app["id"]]

        rejected_resp = admin_client.get("/api/admin/workshop-applications?status=rejected")
        assert rejected_resp.status_code == 200
        assert [row["id"] for row in rejected_resp.json()["data"]] == [rejected_app["id"]]
        assert (
            rejected_resp.json()["data"][0]["rejection_reason"]
            == "Thiếu giấy xác nhận hộ kinh doanh."
        )

        all_resp = admin_client.get("/api/admin/workshop-applications?status=all")
        assert all_resp.status_code == 200
        assert len(all_resp.json()["data"]) == 3


def test_approve_application_activates_artisan_creates_workshop_and_blocks_duplicates(
    make_client: ClientFactory,
    clean_auth_db: str,
    tmp_path: Path,
) -> None:
    _seed_user(
        clean_auth_db,
        email="admin@battrang.vn",
        full_name="Ban Quản Lý",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    buyer_id = _seed_user(
        clean_auth_db,
        email="buyer@battrang.vn",
        full_name="Khách Hàng",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )

    _seed_user(
        clean_auth_db,
        email="artisan-role@battrang.vn",
        full_name="Nghệ nhân Vai trò",
        role=UserRole.ARTISAN,
        password="ArtisanPassword1",
    )

    clock = MutableClock()
    with make_client(media_root=str(tmp_path), clock=clock) as public_client:
        app_one = _submit_application(
            public_client,
            email="artisan-approve@battrang.vn",
            artisan_name="Nghệ nhân Lê Minh",
            name_vi="Xưởng Gốm Men Lam Cổ",
            password="ArtisanPassword1",
        )
        # Seed a conflicting existing Workshop using the same slug to verify collision handling
        app_two = _submit_application(
            public_client,
            email="artisan-collide@battrang.vn",
            artisan_name="Nghệ nhân Phạm Hải",
            name_vi="Xưởng Gốm Men Ngọc",
            password="ArtisanPassword1",
        )

    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            db.add(
                Workshop(
                    owner_user_id=buyer_id,
                    application_id=None,
                    slug=str(app_two["proposed_slug"]),
                    name_vi="Xưởng Trước Đó",
                    artisan_name="Chủ cũ",
                    phone="0901234567",
                    address_vi="Xóm 1, Xã Bát Tràng, Thành phố Hà Nội",
                    history_vi="Lịch sử xưởng trước đó.",
                    opening_hours="08:00 - 17:00",
                    is_verified=True,
                    is_active=True,
                )
            )
            db.commit()
    finally:
        engine.dispose()

    app_id = str(app_one["id"])

    # Unauthenticated / Buyer / Missing CSRF checks
    with make_client(media_root=str(tmp_path), auto_csrf=False) as raw_client:
        no_csrf = raw_client.post(f"/api/admin/workshop-applications/{app_id}/approve")
        assert no_csrf.status_code == 403
        assert no_csrf.json()["error"]["code"] == "CSRF_INVALID"

    with make_client(media_root=str(tmp_path)) as buyer_client:
        _login(buyer_client, email="buyer@battrang.vn", password="BuyerPassword1")
        buyer_forbidden = buyer_client.post(f"/api/admin/workshop-applications/{app_id}/approve")
        assert buyer_forbidden.status_code == 403
        assert buyer_forbidden.json()["error"]["code"] == "FORBIDDEN"

    with make_client(media_root=str(tmp_path)) as role_artisan_client:
        _login(role_artisan_client, email="artisan-role@battrang.vn", password="ArtisanPassword1")
        artisan_forbidden = role_artisan_client.post(
            f"/api/admin/workshop-applications/{app_id}/approve"
        )
        assert artisan_forbidden.status_code == 403
        assert artisan_forbidden.json()["error"]["code"] == "FORBIDDEN"

    # Artisan cannot log in before Admin approval
    with make_client(media_root=str(tmp_path)) as artisan_client:
        pre_login = artisan_client.post(
            "/api/auth/login",
            json={"email": "artisan-approve@battrang.vn", "password": "ArtisanPassword1"},
        )
        assert pre_login.status_code == 403
        assert pre_login.json()["error"]["code"] == "ACCOUNT_INACTIVE"

    # Admin approves application atomically
    with make_client(media_root=str(tmp_path), clock=clock) as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")
        not_found = admin_client.post(f"/api/admin/workshop-applications/{uuid.uuid4()}/approve")
        assert not_found.status_code == 404
        assert not_found.json()["error"]["code"] == "APPLICATION_NOT_FOUND"

        approve_resp = admin_client.post(f"/api/admin/workshop-applications/{app_id}/approve")
        assert approve_resp.status_code == 200, approve_resp.text
        data = approve_resp.json()["data"]
        assert data["application"]["status"] == "approved"
        assert data["counts"] == {"pending": 1, "approved": 1, "rejected": 0, "all": 2}
        assert data["workshop"]["is_verified"] is True
        assert data["workshop"]["is_active"] is True
        assert data["workshop"]["slug"] == app_one["proposed_slug"]
        assert data["workshop"]["cover_media_id"] == data["application"]["workshop_media"][0]["id"]

        # Duplicate approve and reject-after-approve return 409 Conflict
        dup_approve = admin_client.post(f"/api/admin/workshop-applications/{app_id}/approve")
        assert dup_approve.status_code == 409
        assert dup_approve.json()["error"]["code"] == "APPLICATION_ALREADY_REVIEWED"

        reject_after_approve = admin_client.post(
            f"/api/admin/workshop-applications/{app_id}/reject",
            json={"reason": "Thử từ chối hồ sơ đã duyệt."},
        )
        assert reject_after_approve.status_code == 409
        assert reject_after_approve.json()["error"]["code"] == "APPLICATION_ALREADY_REVIEWED"

        # Colliding workshop slug receives -2 suffix automatically
        collide_resp = admin_client.post(
            f"/api/admin/workshop-applications/{app_two['id']}/approve"
        )
        assert collide_resp.status_code == 200
        assert collide_resp.json()["data"]["workshop"]["slug"] == f"{app_two['proposed_slug']}-2"

    # Verify DB state and AuditLog
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            ws = db.scalar(select(Workshop).where(Workshop.application_id == uuid.UUID(app_id)))
            assert ws is not None
            assert ws.is_verified is True
            assert ws.is_active is True
            assert str(ws.cover_media_id) == data["application"]["workshop_media"][0]["id"]
            media_rows = db.scalars(
                select(WorkshopMedia).where(WorkshopMedia.workshop_id == ws.id)
            ).all()
            assert len(media_rows) == 3
            assert sum(1 for m in media_rows if m.kind == WorkshopMediaKind.GALLERY.value) == 2
            assert sum(1 for m in media_rows if m.kind == WorkshopMediaKind.CERTIFICATE.value) == 1

            owner = db.scalar(select(User).where(User.id == ws.owner_user_id))
            assert owner is not None
            assert owner.is_active is True
            assert owner.role == UserRole.ARTISAN.value

            audit_row = db.scalar(
                select(AuditLog).where(
                    AuditLog.action == AuditAction.WORKSHOP_APPLICATION_APPROVED.value,
                    AuditLog.target_id == app_id,
                )
            )
            assert audit_row is not None
            assert audit_row.target_type == "workshop_application"
            assert audit_row.actor_email == "admin@battrang.vn"
    finally:
        engine.dispose()

    # Approved Artisan can now sign in and access /nghe-nhan
    with make_client(media_root=str(tmp_path)) as artisan_client:
        login_resp = artisan_client.post(
            "/api/auth/login",
            json={"email": "artisan-approve@battrang.vn", "password": "ArtisanPassword1"},
        )
        assert login_resp.status_code == 200
        portal_resp = artisan_client.get("/nghe-nhan")
        assert portal_resp.status_code == 200


def test_reject_workshop_application_requires_reason_logs_audit_and_keeps_artisan_inactive(
    make_client: ClientFactory,
    clean_auth_db: str,
    tmp_path: Path,
) -> None:
    _seed_user(
        clean_auth_db,
        email="admin@battrang.vn",
        full_name="Ban Quản Lý",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="buyer@battrang.vn",
        full_name="Khách Hàng",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="artisan@battrang.vn",
        full_name="Nghệ nhân",
        role=UserRole.ARTISAN,
        password="ArtisanPassword1",
    )

    with make_client(media_root=str(tmp_path)) as public_client:
        app_payload = _submit_application(
            public_client,
            email="artisan-reject@battrang.vn",
            name_vi="Xưởng Gốm Chưa Đạt",
            password="ArtisanPassword1",
        )

    app_id = str(app_payload["id"])

    for role_email, role_pass in (
        ("buyer@battrang.vn", "BuyerPassword1"),
        ("artisan@battrang.vn", "ArtisanPassword1"),
    ):
        with make_client(media_root=str(tmp_path)) as role_client:
            _login(role_client, email=role_email, password=role_pass)
            forbidden = role_client.post(
                f"/api/admin/workshop-applications/{app_id}/reject",
                json={"reason": "Lý do không hợp lệ từ role khác."},
            )
            assert forbidden.status_code == 403
            assert forbidden.json()["error"]["code"] == "FORBIDDEN"

    with make_client(media_root=str(tmp_path)) as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")

        # Empty, < 5-char, or > 2000-char reasons return 422
        for bad_reason in ("", "   ", "abc", "x" * 2001):
            bad_resp = admin_client.post(
                f"/api/admin/workshop-applications/{app_id}/reject",
                json={"reason": bad_reason},
            )
            assert bad_resp.status_code == 422
            err_body = bad_resp.json()
            assert err_body["error"]["code"] == "VALIDATION_ERROR"
            assert "reason" in err_body["meta"]["field_errors"]

        reject_resp = admin_client.post(
            f"/api/admin/workshop-applications/{app_id}/reject",
            json={"reason": "  Ảnh giấy chứng nhận bị mờ, vui lòng chụp rõ nét hơn.  "},
        )
        assert reject_resp.status_code == 200, reject_resp.text
        data = reject_resp.json()["data"]
        assert data["application"]["status"] == "rejected"
        assert (
            data["application"]["rejection_reason"]
            == "Ảnh giấy chứng nhận bị mờ, vui lòng chụp rõ nét hơn."
        )
        assert data["workshop"] is None
        assert data["counts"] == {"pending": 0, "approved": 0, "rejected": 1, "all": 1}

        # Duplicate reject or approve-after-reject return 409
        dup_reject = admin_client.post(
            f"/api/admin/workshop-applications/{app_id}/reject",
            json={"reason": "Lý do khác hợp lệ."},
        )
        assert dup_reject.status_code == 409
        assert dup_reject.json()["error"]["code"] == "APPLICATION_ALREADY_REVIEWED"

        approve_after_reject = admin_client.post(
            f"/api/admin/workshop-applications/{app_id}/approve"
        )
        assert approve_after_reject.status_code == 409
        assert approve_after_reject.json()["error"]["code"] == "APPLICATION_ALREADY_REVIEWED"

    # Rejected Artisan remains inactive and no Workshop row is created
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            ws = db.scalar(select(Workshop).where(Workshop.application_id == uuid.UUID(app_id)))
            assert ws is None
            app_row = db.scalar(
                select(WorkshopApplication).where(WorkshopApplication.id == uuid.UUID(app_id))
            )
            assert app_row is not None
            assert app_row.user.is_active is False

            audit_row = db.scalar(
                select(AuditLog).where(
                    AuditLog.action == AuditAction.WORKSHOP_APPLICATION_REJECTED.value,
                    AuditLog.target_id == app_id,
                )
            )
            assert audit_row is not None
            assert audit_row.target_type == "workshop_application"
            assert (
                audit_row.details["rejection_reason"]
                == "Ảnh giấy chứng nhận bị mờ, vui lòng chụp rõ nét hơn."
            )
    finally:
        engine.dispose()

    with make_client(media_root=str(tmp_path)) as artisan_client:
        login_resp = artisan_client.post(
            "/api/auth/login",
            json={"email": "artisan-reject@battrang.vn", "password": "ArtisanPassword1"},
        )
        assert login_resp.status_code == 403
        assert login_resp.json()["error"]["code"] == "ACCOUNT_INACTIVE"


def test_admin_review_ssr_page_enforces_rbac_syncs_sidebar_and_renders_bilingual(
    make_client: ClientFactory,
    clean_auth_db: str,
    tmp_path: Path,
) -> None:
    _seed_user(
        clean_auth_db,
        email="admin@battrang.vn",
        full_name="Ban Quản Lý",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="buyer@battrang.vn",
        full_name="Khách Hàng",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="artisan@battrang.vn",
        full_name="Nghệ Nhân",
        role=UserRole.ARTISAN,
        password="ArtisanPassword1",
    )

    with make_client(media_root=str(tmp_path)) as public_client:
        _submit_application(
            public_client,
            email="ssr-pending@battrang.vn",
            name_vi="Xưởng Gốm Hiên Vân",
            name_en="Hien Van Ceramic Studio",
        )

    with make_client(media_root=str(tmp_path)) as anon_client:
        anon_resp = anon_client.get("/quan-tri/ho-so-cho-duyet", follow_redirects=False)
        assert anon_resp.status_code == 303
        assert anon_resp.headers["location"] == "/dang-nhap?next=/quan-tri/ho-so-cho-duyet"

    for role_email, role_pass in (
        ("buyer@battrang.vn", "BuyerPassword1"),
        ("artisan@battrang.vn", "ArtisanPassword1"),
    ):
        with make_client(media_root=str(tmp_path)) as role_client:
            _login(role_client, email=role_email, password=role_pass)
            forbidden = role_client.get("/quan-tri/ho-so-cho-duyet")
            assert forbidden.status_code == 403

    with make_client(media_root=str(tmp_path)) as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")

        # Sidebar sync verified on /quan-tri as well
        overview_resp = admin_client.get("/quan-tri")
        assert overview_resp.status_code == 200
        overview_plain = overview_resp.text.replace("\u00a0", " ")
        assert 'href="/quan-tri/ho-so-cho-duyet"' in overview_resp.text
        assert "Duyệt hộ gia đình" in overview_plain

        vi_resp = admin_client.get("/quan-tri/ho-so-cho-duyet")
        assert vi_resp.status_code == 200
        assert "cookie" in vi_resp.headers.get("vary", "").lower()
        vi_plain = vi_resp.text.replace("\u00a0", " ")
        assert "Duyệt hộ gia đình" in vi_plain
        assert "Xưởng Gốm Hiên Vân" in vi_plain
        assert "/static/js/admin_workshop_review.js" in vi_resp.text
        assert "| vCraft Bát Tràng" in vi_plain

        admin_client.cookies.set(LANG_COOKIE_NAME, "en")
        en_resp = admin_client.get("/quan-tri/ho-so-cho-duyet")
        assert en_resp.status_code == 200
        en_plain = en_resp.text.replace("\u00a0", " ")
        assert "Workshop Approvals" in en_plain
        assert "Hien Van Ceramic Studio" in en_plain
        assert "| vCraft Bát Tràng" in en_plain


def test_public_header_portal_links_workspace_logout_and_typography_consistency(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
    _seed_user(
        clean_auth_db,
        email="admin@battrang.vn",
        full_name="Ban Quản Lý",
        role=UserRole.ADMIN,
        password="AdminPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="artisan@battrang.vn",
        full_name="Nghệ Nhân An",
        role=UserRole.ARTISAN,
        password="ArtisanPassword1",
    )
    _seed_user(
        clean_auth_db,
        email="buyer@battrang.vn",
        full_name="Khách Hàng Bình",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )

    with make_client() as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")
        home_admin = admin_client.get("/")
        assert home_admin.status_code == 200
        assert 'data-dropdown-toggle="account-menu"' in home_admin.text
        assert 'id="account-menu-panel"' in home_admin.text
        assert 'href="/quan-tri"' in home_admin.text
        assert 'href="/nghe-nhan"' not in home_admin.text
        assert 'href="/yeu-cau-bao-gia/tao"' not in home_admin.text
        assert "data-theme-toggle" in home_admin.text
        assert 'action="/lang"' in home_admin.text

        overview_resp = admin_client.get("/quan-tri")
        assert overview_resp.status_code == 200
        assert 'data-dropdown-toggle="account-menu"' in overview_resp.text
        assert 'id="account-menu-panel"' in overview_resp.text
        assert "text-2xl font-bold text-cobalt sm:text-3xl" in overview_resp.text
        assert "text-sm leading-relaxed text-ink-muted sm:text-base" in overview_resp.text
        assert 'action="/dang-xuat"' in overview_resp.text
        assert 'href="/quan-tri/ho-so-cho-duyet"' in overview_resp.text

    with make_client() as artisan_client:
        _login(artisan_client, email="artisan@battrang.vn", password="ArtisanPassword1")
        home_artisan = artisan_client.get("/")
        assert home_artisan.status_code == 200
        assert 'href="/nghe-nhan"' in home_artisan.text
        assert 'href="/quan-tri"' not in home_artisan.text
        assert 'href="/yeu-cau-bao-gia/tao"' not in home_artisan.text

        portal_artisan = artisan_client.get("/nghe-nhan")
        assert portal_artisan.status_code == 200
        assert "text-2xl font-bold text-cobalt sm:text-3xl" in portal_artisan.text
        assert "text-sm leading-relaxed text-ink-muted sm:text-base" in portal_artisan.text
        assert 'action="/dang-xuat"' in portal_artisan.text

        forbidden_admin = artisan_client.get("/quan-tri")
        assert forbidden_admin.status_code == 403
        assert 'href="/nghe-nhan"' in forbidden_admin.text

    with make_client() as buyer_client:
        _login(buyer_client, email="buyer@battrang.vn", password="BuyerPassword1")
        home_buyer = buyer_client.get("/")
        assert home_buyer.status_code == 200
        assert 'href="/yeu-cau-bao-gia/tao"' in home_buyer.text
        assert 'href="/quan-tri"' not in home_buyer.text
        assert 'href="/nghe-nhan"' not in home_buyer.text
        assert "Khách Hàng Bình" in home_buyer.text
