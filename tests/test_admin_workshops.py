"""Integration tests for Admin direct workshop provisioning and lock/unlock (Issue #9)."""

import json
import unicodedata
import uuid
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.security import Argon2PasswordHasher
from app.i18n import LANG_COOKIE_NAME
from app.models.audit import AuditLog
from app.models.auth import User, UserRole, UserSession
from app.models.workshop import Workshop
from app.repositories.workshop_repository import WorkshopRepository
from app.services.audit_service import AuditAction
from tests.conftest import ClientFactory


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


def _seed_workshop(
    db_url: str,
    *,
    owner_email: str,
    owner_name: str,
    slug: str,
    name_vi: str,
    name_en: str | None = None,
    phone: str = "0912345678",
    is_active: bool = True,
    is_verified: bool = True,
    locked_reason: str | None = None,
) -> tuple[uuid.UUID, uuid.UUID]:
    hasher = Argon2PasswordHasher()
    engine = create_engine(db_url)
    try:
        with Session(engine) as db:
            owner = User(
                email=owner_email,
                full_name=owner_name,
                password_hash=hasher.hash("ArtisanPassword1"),
                role=UserRole.ARTISAN.value,
                is_active=is_active,
            )
            db.add(owner)
            db.flush()
            workshop = Workshop(
                owner_user_id=owner.id,
                application_id=None,
                slug=slug,
                name_vi=name_vi,
                name_en=name_en,
                artisan_name=owner_name,
                phone=phone,
                address_vi="Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
                address_en="Hamlet 3, Bát Tràng Commune, Hanoi",
                history_vi="Gia đình làm gốm truyền thống nhiều đời tại Bát Tràng.",
                opening_hours="08:00 - 17:30",
                is_open_now=True,
                has_experience=False,
                is_verified=is_verified,
                is_active=is_active,
                locked_reason=locked_reason,
                locked_at=datetime(2026, 11, 28, 10, 0, tzinfo=UTC) if not is_active else None,
            )
            db.add(workshop)
            db.commit()
            return workshop.id, owner.id
    finally:
        engine.dispose()


def _login(client, *, email: str, password: str) -> None:  # type: ignore[no-untyped-def]
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text


def test_list_admin_workshops_enforces_rbac(
    make_client: ClientFactory,
    clean_auth_db: str,
) -> None:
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
        full_name="Nghệ nhân An",
        role=UserRole.ARTISAN,
        password="ArtisanPassword1",
    )

    with make_client() as anon:
        resp = anon.get("/api/admin/workshops")
        assert resp.status_code == 401

    with make_client() as buyer_client:
        _login(buyer_client, email="buyer@battrang.vn", password="BuyerPassword1")
        assert buyer_client.get("/api/admin/workshops").status_code == 403

    with make_client() as artisan_client:
        _login(artisan_client, email="artisan@battrang.vn", password="ArtisanPassword1")
        assert artisan_client.get("/api/admin/workshops").status_code == 403


def test_list_admin_workshops_search_status_filter_and_active_helper(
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
    active_id, _ = _seed_workshop(
        clean_auth_db,
        owner_email="men-lam@battrang.vn",
        owner_name="Nghệ nhân Nguyễn Văn Minh",
        slug="xuong-men-lam-co",
        name_vi="Xưởng Gốm Men Lam Cổ",
        name_en="Ancient Cobalt Glaze Workshop",
        phone="0911222333",
        is_active=True,
    )
    locked_id, _ = _seed_workshop(
        clean_auth_db,
        owner_email="men-ngoc@battrang.vn",
        owner_name="Nghệ nhân Trần Thị Hoa",
        slug="xuong-men-ngoc",
        name_vi="Xưởng Gốm Men Ngọc",
        name_en="Celadon Pottery House",
        phone="0988777666",
        is_active=False,
        locked_reason="Tạm ngưng kiểm tra chất lượng",
    )

    with make_client() as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")

        all_resp = admin_client.get("/api/admin/workshops")
        assert all_resp.status_code == 200, all_resp.text
        all_body = all_resp.json()
        assert all_body["meta"]["counts"] == {"active": 1, "locked": 1, "all": 2}
        assert len(all_body["data"]) == 2
        by_id = {item["id"]: item for item in all_body["data"]}
        assert by_id[str(active_id)]["owner_email"] == "men-lam@battrang.vn"
        assert by_id[str(active_id)]["is_active"] is True
        assert by_id[str(active_id)]["is_verified"] is True
        assert by_id[str(locked_id)]["is_active"] is False
        assert by_id[str(locked_id)]["locked_reason"] == "Tạm ngưng kiểm tra chất lượng"
        assert by_id[str(locked_id)]["locked_at"] is not None

        active_resp = admin_client.get("/api/admin/workshops?status=active")
        assert active_resp.status_code == 200
        assert [item["id"] for item in active_resp.json()["data"]] == [str(active_id)]

        locked_resp = admin_client.get("/api/admin/workshops?status=locked")
        assert locked_resp.status_code == 200
        assert [item["id"] for item in locked_resp.json()["data"]] == [str(locked_id)]

        search_email = admin_client.get("/api/admin/workshops?q=MEN-NGOC@battrang")
        assert search_email.status_code == 200
        assert [item["id"] for item in search_email.json()["data"]] == [str(locked_id)]

        search_name = admin_client.get("/api/admin/workshops?q=Celadon")
        assert search_name.status_code == 200
        assert [item["id"] for item in search_name.json()["data"]] == [str(locked_id)]

        search_artisan = admin_client.get("/api/admin/workshops?q=Văn Minh&status=active")
        assert search_artisan.status_code == 200
        assert [item["id"] for item in search_artisan.json()["data"]] == [str(active_id)]

        for query in ("men lam", "VAN MINH", unicodedata.normalize("NFD", "Men Lam")):
            resp = admin_client.get("/api/admin/workshops", params={"q": query})
            assert resp.status_code == 200, query
            assert [item["id"] for item in resp.json()["data"]] == [str(active_id)]

        for wildcard in ("%", "_", "\\"):
            resp = admin_client.get("/api/admin/workshops", params={"q": wildcard})
            assert resp.status_code == 200, wildcard
            assert resp.json()["data"] == []

        invalid_status = admin_client.get("/api/admin/workshops?status=bogus")
        assert invalid_status.status_code == 422

    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            active_rows = WorkshopRepository(db).list_active_workshops()
            assert [row.id for row in active_rows] == [active_id]
    finally:
        engine.dispose()


def _provision_payload(
    *,
    email: str = "truc-tiep@battrang.vn",
    artisan_name: str = "Nghệ nhân Lê Văn Tâm",
    name_vi: str = "Xưởng Gốm Tam Hợp",
    initial_password: str | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "artisan_name": artisan_name,
        "email": email,
        "phone": "0912 888 999",
        "name_vi": name_vi,
        "name_en": "Tam Hop Ceramic Workshop",
        "address_vi": "Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
        "history_vi": "Xưởng gốm gia truyền ba đời chuyên men rạn và men lam vẽ tay.",
        "opening_hours": "08:00 - 17:30",
        "has_experience": True,
    }
    if initial_password is not None:
        payload["initial_password"] = initial_password
    return payload


def test_provision_workshop_autogenerates_password_and_never_logs_plaintext(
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

    with make_client() as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")
        resp = admin_client.post("/api/admin/workshops", json=_provision_payload())
        assert resp.status_code == 201, resp.text
        body = resp.json()["data"]

        account = body["account"]
        workshop = body["workshop"]
        generated_password = account["initial_password"]
        assert account["email"] == "truc-tiep@battrang.vn"
        assert account["password_auto_generated"] is True
        assert len(generated_password) >= 12
        assert any(ch.isalpha() for ch in generated_password)
        assert any(ch.isdigit() for ch in generated_password)

        assert workshop["application_id"] is None
        assert workshop["is_verified"] is True
        assert workshop["is_active"] is True
        assert workshop["slug"] == "xuong-gom-tam-hop"
        assert body["counts"] == {"active": 1, "locked": 0, "all": 1}

        audit_resp = admin_client.get(
            f"/api/admin/audit-logs?action={AuditAction.WORKSHOP_PROVISIONED.value}"
        )
        assert audit_resp.status_code == 200
        entries = audit_resp.json()["data"]
        assert len(entries) == 1
        serialized_audit = json.dumps(entries[0], ensure_ascii=False)
        assert generated_password not in serialized_audit

    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            logs = db.scalars(
                select(AuditLog).where(AuditLog.action == AuditAction.WORKSHOP_PROVISIONED.value)
            ).all()
            assert len(logs) == 1
            assert generated_password not in json.dumps(logs[0].details, ensure_ascii=False)
    finally:
        engine.dispose()

    with make_client() as artisan_client:
        login = artisan_client.post(
            "/api/auth/login",
            json={"email": "truc-tiep@battrang.vn", "password": generated_password},
        )
        assert login.status_code == 200
        assert login.json()["data"]["user"]["role"] == "artisan"
        assert artisan_client.get("/api/auth/me").status_code == 403


def test_provision_workshop_custom_password_validation_duplicates_rbac_and_csrf(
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
        email="buyer@battrang.vn",
        full_name="Khách Hàng",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )

    with make_client() as anon:
        assert anon.post("/api/admin/workshops", json=_provision_payload()).status_code == 401

    with make_client() as buyer_client:
        _login(buyer_client, email="buyer@battrang.vn", password="BuyerPassword1")
        assert (
            buyer_client.post("/api/admin/workshops", json=_provision_payload()).status_code == 403
        )

    with make_client(auto_csrf=False) as no_csrf_admin:
        # Obtain CSRF cookie first then login with explicit header, omit header on target call
        no_csrf_admin.get("/")
        csrf = no_csrf_admin.cookies.get("vcraft_csrf")
        assert csrf is not None
        login_resp = no_csrf_admin.post(
            "/api/auth/login",
            json={"email": "admin@battrang.vn", "password": "AdminPassword1"},
            headers={"X-CSRF-Token": csrf},
        )
        assert login_resp.status_code == 200
        no_csrf_resp = no_csrf_admin.post("/api/admin/workshops", json=_provision_payload())
        assert no_csrf_resp.status_code == 403
        assert no_csrf_resp.json()["error"]["code"] == "CSRF_INVALID"

    with make_client() as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")

        # Weak custom password rejected
        weak_resp = admin_client.post(
            "/api/admin/workshops",
            json=_provision_payload(email="weak@battrang.vn", initial_password="short"),
        )
        assert weak_resp.status_code == 422
        assert "initial_password" in weak_resp.json()["meta"]["field_errors"]

        # Valid custom password creates account and workshop
        custom_resp = admin_client.post(
            "/api/admin/workshops",
            json=_provision_payload(
                email="custom@battrang.vn",
                name_vi="Xưởng Gốm Tam Hợp",
                initial_password="CustomPassword1",
            ),
        )
        assert custom_resp.status_code == 201, custom_resp.text
        custom_data = custom_resp.json()["data"]
        assert custom_data["account"]["password_auto_generated"] is False
        assert custom_data["account"]["initial_password"] == "CustomPassword1"
        assert custom_data["workshop"]["slug"] == "xuong-gom-tam-hop"

        # Same workshop name with different email gets -2 slug suffix
        second_resp = admin_client.post(
            "/api/admin/workshops",
            json=_provision_payload(
                email="second@battrang.vn",
                name_vi="Xưởng Gốm Tam Hợp",
                initial_password="SecondPassword1",
            ),
        )
        assert second_resp.status_code == 201, second_resp.text
        assert second_resp.json()["data"]["workshop"]["slug"] == "xuong-gom-tam-hop-2"

        # Duplicate email returns 409 EMAIL_ALREADY_EXISTS
        dup_resp = admin_client.post(
            "/api/admin/workshops",
            json=_provision_payload(email="CUSTOM@battrang.vn", initial_password="ThirdPassword1"),
        )
        assert dup_resp.status_code == 409
        assert dup_resp.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"

    with make_client() as artisan_client:
        _login(artisan_client, email="custom@battrang.vn", password="CustomPassword1")
        assert (
            artisan_client.get("/api/auth/me").json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"
        )


def test_lock_and_unlock_workshop_revokes_all_sessions_immediately_and_records_audit(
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

    with (
        make_client() as admin_client,
        make_client() as artisan_c1,
        make_client() as artisan_c2,
    ):
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")
        provision_resp = admin_client.post(
            "/api/admin/workshops",
            json=_provision_payload(
                email="tam-hop@battrang.vn",
                initial_password="ArtisanPassword1",
            ),
        )
        assert provision_resp.status_code == 201, provision_resp.text
        workshop_id = uuid.UUID(provision_resp.json()["data"]["workshop"]["id"])
        owner_id = uuid.UUID(provision_resp.json()["data"]["account"]["user_id"])

        # Artisan logs in across two independent browser sessions.
        _login(artisan_c1, email="tam-hop@battrang.vn", password="ArtisanPassword1")
        changed = artisan_c1.post(
            "/api/auth/change-password",
            json={"current_password": "ArtisanPassword1", "new_password": "ChangedPassword2"},
        )
        assert changed.status_code == 200
        _login(artisan_c2, email="tam-hop@battrang.vn", password="ChangedPassword2")
        assert artisan_c1.get("/api/auth/me").status_code == 200
        assert artisan_c2.get("/nghe-nhan", follow_redirects=False).status_code == 200

        engine = create_engine(clean_auth_db)
        try:
            with Session(engine) as db:
                sessions = db.scalars(
                    select(UserSession).where(UserSession.user_id == owner_id)
                ).all()
                assert len(sessions) == 2
        finally:
            engine.dispose()

        # Admin locks workshop with reason.
        lock_resp = admin_client.post(
            f"/api/admin/workshops/{workshop_id}/lock",
            json={"reason": "Vi phạm quy định chất lượng"},
        )
        assert lock_resp.status_code == 200, lock_resp.text
        lock_data = lock_resp.json()["data"]
        assert lock_data["workshop"]["is_active"] is False
        assert lock_data["workshop"]["locked_reason"] == "Vi phạm quy định chất lượng"
        assert lock_data["workshop"]["locked_at"] is not None
        assert lock_data["revoked_sessions"] == 2
        assert lock_data["counts"] == {"active": 0, "locked": 1, "all": 1}

        # Existing Artisan session cookies fail immediately without waiting for TTL.
        assert artisan_c1.get("/api/auth/me").status_code == 401
        ssr_redirect = artisan_c2.get("/nghe-nhan", follow_redirects=False)
        assert ssr_redirect.status_code == 303
        assert ssr_redirect.headers["location"].startswith("/dang-nhap")

        # Re-login while locked returns 403 ACCOUNT_INACTIVE.
        relogin = artisan_c1.post(
            "/api/auth/login",
            json={"email": "tam-hop@battrang.vn", "password": "ChangedPassword2"},
        )
        assert relogin.status_code == 403
        assert relogin.json()["error"]["code"] == "ACCOUNT_INACTIVE"

        engine = create_engine(clean_auth_db)
        try:
            with Session(engine) as db:
                remaining_sessions = db.scalars(
                    select(UserSession).where(UserSession.user_id == owner_id)
                ).all()
                assert remaining_sessions == []
                assert WorkshopRepository(db).list_active_workshops() == []
                lock_logs = db.scalars(
                    select(AuditLog).where(AuditLog.action == AuditAction.WORKSHOP_LOCKED.value)
                ).all()
                assert len(lock_logs) == 1
                assert lock_logs[0].details["locked_reason"] == "Vi phạm quy định chất lượng"
                assert lock_logs[0].details["revoked_sessions"] == 2
        finally:
            engine.dispose()

        # Admin unlocks workshop; Artisan can log in and workshop returns to active list.
        unlock_resp = admin_client.post(f"/api/admin/workshops/{workshop_id}/unlock")
        assert unlock_resp.status_code == 200, unlock_resp.text
        unlock_data = unlock_resp.json()["data"]
        assert unlock_data["workshop"]["is_active"] is True
        assert unlock_data["workshop"]["locked_reason"] is None
        assert unlock_data["workshop"]["locked_at"] is None
        assert unlock_data["counts"] == {"active": 1, "locked": 0, "all": 1}

        _login(artisan_c1, email="tam-hop@battrang.vn", password="ChangedPassword2")
        assert artisan_c1.get("/nghe-nhan", follow_redirects=False).status_code == 200

        engine = create_engine(clean_auth_db)
        try:
            with Session(engine) as db:
                active_ids = [w.id for w in WorkshopRepository(db).list_active_workshops()]
                assert active_ids == [workshop_id]
                unlock_logs = db.scalars(
                    select(AuditLog).where(AuditLog.action == AuditAction.WORKSHOP_UNLOCKED.value)
                ).all()
                assert len(unlock_logs) == 1
        finally:
            engine.dispose()


def test_lock_unlock_edge_cases_empty_body_404_validation_and_rbac(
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
        email="buyer@battrang.vn",
        full_name="Khách Hàng",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    workshop_id, _ = _seed_workshop(
        clean_auth_db,
        owner_email="edge@battrang.vn",
        owner_name="Nghệ nhân Edge",
        slug="xuong-edge",
        name_vi="Xưởng Edge",
    )

    with make_client() as anon:
        assert anon.post(f"/api/admin/workshops/{workshop_id}/lock").status_code == 401
        assert anon.post(f"/api/admin/workshops/{workshop_id}/unlock").status_code == 401

    with make_client() as buyer_client:
        _login(buyer_client, email="buyer@battrang.vn", password="BuyerPassword1")
        assert buyer_client.post(f"/api/admin/workshops/{workshop_id}/lock").status_code == 403
        assert buyer_client.post(f"/api/admin/workshops/{workshop_id}/unlock").status_code == 403

    with make_client() as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")

        # Empty body POST /lock works cleanly with locked_reason=None
        empty_lock = admin_client.post(f"/api/admin/workshops/{workshop_id}/lock")
        assert empty_lock.status_code == 200, empty_lock.text
        assert empty_lock.json()["data"]["workshop"]["locked_reason"] is None

        # Reason longer than 255 characters rejected with 422
        too_long = admin_client.post(
            f"/api/admin/workshops/{workshop_id}/lock",
            json={"reason": "x" * 256},
        )
        assert too_long.status_code == 422
        assert "reason" in too_long.json()["meta"]["field_errors"]

        # Unknown UUID returns 404 WORKSHOP_NOT_FOUND
        missing_id = uuid.uuid4()
        assert admin_client.post(f"/api/admin/workshops/{missing_id}/lock").status_code == 404
        assert admin_client.post(f"/api/admin/workshops/{missing_id}/unlock").status_code == 404


def test_admin_workshops_ssr_page_rbac_sidebar_sync_and_bilingual_render(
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
        email="buyer@battrang.vn",
        full_name="Khách Hàng",
        role=UserRole.BUYER,
        password="BuyerPassword1",
    )
    _seed_workshop(
        clean_auth_db,
        owner_email="ssr-workshop@battrang.vn",
        owner_name="Nghệ nhân SSR",
        slug="xuong-ssr",
        name_vi="Xưởng Gốm Bảo Tồn",
        name_en="Heritage Preservation Workshop",
        is_active=True,
    )

    with make_client() as anon:
        anon_resp = anon.get("/quan-tri/ho-gia-dinh", follow_redirects=False)
        assert anon_resp.status_code == 303
        assert anon_resp.headers["location"].startswith("/dang-nhap")

    with make_client() as buyer_client:
        _login(buyer_client, email="buyer@battrang.vn", password="BuyerPassword1")
        assert buyer_client.get("/quan-tri/ho-gia-dinh").status_code == 403

    with make_client() as admin_client:
        _login(admin_client, email="admin@battrang.vn", password="AdminPassword1")

        # Sidebar stays synchronized across all Admin pages.
        for path in ("/quan-tri", "/quan-tri/ho-so-cho-duyet", "/quan-tri/ho-gia-dinh"):
            page = admin_client.get(path)
            assert page.status_code == 200, path
            assert "Cookie" in page.headers.get("vary", "")
            assert "/quan-tri/ho-gia-dinh" in page.text
            assert "Quản lý" in page.text and "hộ" in page.text

        vi_page = admin_client.get("/quan-tri/ho-gia-dinh")
        assert "<title>Quản lý hộ gia đình | vCraft Bát Tràng</title>" in vi_page.text
        assert "Xưởng Gốm Bảo Tồn" in vi_page.text
        assert "Xã Bát Tràng" in vi_page.text
        assert "Thành phố Hà Nội" in vi_page.text
        assert "admin_workshops.js" in vi_page.text

        admin_client.cookies.set(LANG_COOKIE_NAME, "en")
        en_page = admin_client.get("/quan-tri/ho-gia-dinh")
        assert en_page.status_code == 200
        assert "<title>Workshop Management | vCraft Bát Tràng</title>" in en_page.text
        assert "Heritage Preservation Workshop" in en_page.text
        assert "Bát Tràng Commune" in en_page.text
        assert "Hanoi" in en_page.text
