"""Integration tests for idempotent bilingual Bát Tràng demo seeding (#33)."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.auth import User, UserRole
from app.models.batch import BatchMilestone, BatchProduct, ProductionBatch
from app.models.community import CommunityPost, CommunityPostVisibility
from app.models.media import MediaAsset
from app.models.product import Category, GlazeType, Product, ProductMedia
from app.models.retail_order import (
    RetailOrder,
    RetailOrderItem,
    RetailOrderStatus,
    RetailPaymentMethod,
    RetailPaymentStatus,
)
from app.models.rfq import (
    Rfq,
    RfqActivityLog,
    RfqAllocation,
    RfqBid,
    RfqStatus,
    RfqTarget,
)
from app.models.visit_booking import VisitBooking
from app.models.workshop import (
    Workshop,
    WorkshopApplication,
    WorkshopApplicationStatus,
    WorkshopMedia,
)
from app.services.rfq_attachment import validate_logo
from app.services.rfq_comparison import DeliveryWindow
from app.services.rfq_optimizer import BidInput, optimize_rfq_allocations
from app.services.vietqr_service import (
    SUPPORTED_BANK_BINS,
    is_valid_bank_account_number,
)
from tests.conftest import ClientFactory

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BOUNDARY_PATH = PROJECT_ROOT / "app" / "static" / "data" / "battrang_boundary.geojson"


def _point_in_polygon(lon: float, lat: float, ring: list[list[float]]) -> bool:
    """Ray-casting check verifying (lon, lat) lies inside a GeoJSON exterior ring."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _load_battrang_outer_ring() -> list[list[float]]:
    data = json.loads(BOUNDARY_PATH.read_text(encoding="utf-8"))
    for feature in data["features"]:
        if feature["properties"].get("feature_kind") == "boundary":
            ring: list[list[float]] = feature["geometry"]["coordinates"][0]
            return ring
    raise AssertionError("Boundary polygon missing from battrang_boundary.geojson")


def _table_counts(db: Session) -> dict[str, int]:
    models: tuple[tuple[str, type[Any]], ...] = (
        ("users", User),
        ("workshop_applications", WorkshopApplication),
        ("workshops", Workshop),
        ("workshop_media", WorkshopMedia),
        ("categories", Category),
        ("products", Product),
        ("product_media", ProductMedia),
        ("production_batches", ProductionBatch),
        ("batch_products", BatchProduct),
        ("batch_milestones", BatchMilestone),
        ("rfqs", Rfq),
        ("rfq_targets", RfqTarget),
        ("rfq_bids", RfqBid),
        ("rfq_allocations", RfqAllocation),
        ("rfq_activity_logs", RfqActivityLog),
        ("retail_orders", RetailOrder),
        ("retail_order_items", RetailOrderItem),
        ("workshop_visit_bookings", VisitBooking),
        ("community_posts", CommunityPost),
        ("media_assets", MediaAsset),
    )
    return {
        name: int(db.scalar(select(func.count()).select_from(model)) or 0) for name, model in models
    }


def _make_seed_settings(db_url: str, tmp_path: Path) -> Settings:
    return Settings(
        database_url=db_url,
        media_root=str(tmp_path / "media"),
        rfq_attachment_root=str(tmp_path / "rfq_attachments"),
    )


def test_seed_demo_data_is_idempotent_and_satisfies_domain_invariants(
    clean_auth_db: str,
    tmp_path: Path,
) -> None:
    from app.seed import seed_demo_data

    settings = _make_seed_settings(clean_auth_db, tmp_path)
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            first_summary = seed_demo_data(db, settings)
            counts_first = _table_counts(db)

        with Session(engine) as db:
            second_summary = seed_demo_data(db, settings)
            counts_second = _table_counts(db)

            assert counts_second == counts_first
            assert second_summary == first_summary
            assert first_summary.retail_orders == 3
            assert first_summary.visit_bookings == 3

            # Accounts across all 3 roles
            admin_users = db.scalars(select(User).where(User.role == UserRole.ADMIN.value)).all()
            buyer_users = db.scalars(select(User).where(User.role == UserRole.BUYER.value)).all()
            artisan_users = db.scalars(
                select(User).where(User.role == UserRole.ARTISAN.value)
            ).all()
            assert any(u.email == "admin@vcraft.vn" for u in admin_users)
            assert any(u.email == "buyer@vcraft.vn" for u in buyer_users)
            assert len(buyer_users) >= 2
            active_artisans = [u for u in artisan_users if u.is_active]
            pending_artisans = [u for u in artisan_users if not u.is_active]
            assert len(active_artisans) == 7
            assert len(pending_artisans) == 4

            # Workshops & pending applications
            workshops = db.scalars(select(Workshop)).all()
            assert len(workshops) == 7
            workshop_names = {ws.name_vi for ws in workshops}
            assert {"Xưởng An Gốm", "Gốm Mộc", "Nhà Gốm Lam"}.issubset(workshop_names)

            vietqr_workshops = [ws for ws in workshops if ws.supports_vietqr]
            cod_only_workshops = [ws for ws in workshops if not ws.supports_vietqr]
            assert len(vietqr_workshops) >= 3
            assert len(cod_only_workshops) >= 1
            vietqr_slugs = {ws.slug for ws in vietqr_workshops}
            assert {"xuong-an-gom", "gom-moc", "nha-gom-lam"}.issubset(vietqr_slugs)
            for ws in vietqr_workshops:
                assert ws.bank_bin in SUPPORTED_BANK_BINS
                assert ws.bank_account_number is not None
                assert is_valid_bank_account_number(ws.bank_account_number)
                assert ws.bank_account_holder is not None
                assert ws.bank_account_holder == ws.bank_account_holder.upper()

            ring = _load_battrang_outer_ring()
            for ws in workshops:
                assert ws.is_verified is True
                assert ws.is_active is True
                assert ws.latitude is not None and ws.longitude is not None
                assert _point_in_polygon(float(ws.longitude), float(ws.latitude), ring), (
                    f"Workshop {ws.slug} coords ({ws.longitude}, {ws.latitude}) outside Bát Tràng"
                )
                assert "Gia Lâm" not in ws.address_vi
                assert "Thôn Bát Tràng" not in ws.address_vi

            pending_apps = db.scalars(
                select(WorkshopApplication).where(
                    WorkshopApplication.status == WorkshopApplicationStatus.PENDING.value
                )
            ).all()
            assert len(pending_apps) == 4
            for app_row in pending_apps:
                assert "Gia Lâm" not in app_row.address_vi
                assert "Thôn Bát Tràng" not in app_row.address_vi

            # Products across all 5 categories and glaze families
            products = db.scalars(select(Product)).all()
            assert len(products) == 24
            categories = db.scalars(select(Category)).all()
            assert len({p.category_id for p in products}) == len(categories) == 5
            glazes = {p.glaze_type for p in products}
            assert {
                GlazeType.MEN_LAM.value,
                GlazeType.MEN_RAN.value,
                GlazeType.MEN_NGOC.value,
                GlazeType.GOM_MOC.value,
                GlazeType.MEN_NAU.value,
            }.issubset(glazes)
            assert all(p.stock_quantity >= 0 for p in products)
            rfq_only_products = [p for p in products if not p.sale_enabled]
            low_stock_products = [
                p for p in products if p.sale_enabled and 1 <= p.stock_quantity <= 5
            ]
            normal_stock_products = [
                p for p in products if p.sale_enabled and 10 <= p.stock_quantity <= 40
            ]
            assert len(rfq_only_products) >= 1
            assert any(p.slug == "binh-gom-khong-gian-sen-lam" for p in rfq_only_products)
            assert len(low_stock_products) >= 1
            assert any(
                p.slug == "binh-sen-men-lam-co-dien" and p.stock_quantity == 2
                for p in low_stock_products
            )
            assert len(normal_stock_products) >= 18

            # Production batches including iconic BT-026 with 4 milestones
            batches = db.scalars(select(ProductionBatch)).all()
            assert 8 <= len(batches) <= 10
            bt026 = db.scalar(select(ProductionBatch).where(ProductionBatch.batch_code == "BT-026"))
            assert bt026 is not None
            assert bt026.quantity == 500
            assert bt026.status == "completed"
            milestones = db.scalars(
                select(BatchMilestone)
                .where(BatchMilestone.batch_id == bt026.id)
                .order_by(BatchMilestone.sort_order)
            ).all()
            assert len(milestones) == 4
            for ms in milestones:
                assert ms.media_asset_id is not None

            # Real WebP files generated by MediaService exist for every MediaAsset
            media_root = Path(settings.media_root)
            assets = db.scalars(select(MediaAsset)).all()
            assert len(assets) >= 12
            for asset in assets:
                for rel_path in (asset.thumb_path, asset.medium_path, asset.large_path):
                    file_path = media_root / rel_path
                    assert file_path.is_file(), f"Missing WebP file: {file_path}"
                    with Image.open(file_path) as img:
                        assert img.format == "WEBP"

            # RFQs spanning bidding (RFQ-026, RFQ-029), in_production (RFQ-027), draft, delivered
            rfqs = db.scalars(select(Rfq)).all()
            assert len(rfqs) == 5
            statuses = {r.status for r in rfqs}
            assert {
                RfqStatus.BIDDING.value,
                RfqStatus.IN_PRODUCTION.value,
                RfqStatus.DRAFT.value,
                RfqStatus.DELIVERED.value,
            }.issubset(statuses)

            rfq029 = db.scalar(select(Rfq).where(Rfq.rfq_code == "RFQ-029"))
            assert rfq029 is not None
            assert rfq029.status == RfqStatus.BIDDING.value
            bids_029 = db.scalars(select(RfqBid).where(RfqBid.rfq_id == rfq029.id)).all()
            assert len(bids_029) >= 2
            window_029 = DeliveryWindow.for_order(rfq029.deadline, rfq029.status, datetime.now(UTC))
            assert any(window_029.days_late(b.lead_time_days) > 0 for b in bids_029)
            assert any(window_029.days_late(b.lead_time_days) == 0 for b in bids_029)

            # Retail orders (VietQR pending, paid+delivered linked to BT-026, COD pending)
            retail_orders = db.scalars(select(RetailOrder)).all()
            assert len(retail_orders) == 3
            orders_by_code = {o.order_code: o for o in retail_orders}
            order_vietqr = orders_by_code["DH-2026-VQ01"]
            assert order_vietqr.payment_method == RetailPaymentMethod.BANK_TRANSFER.value
            assert order_vietqr.status == RetailOrderStatus.PENDING.value
            assert order_vietqr.payment_status == RetailPaymentStatus.UNPAID.value
            vietqr_ws = db.get(Workshop, order_vietqr.workshop_id)
            assert vietqr_ws is not None and vietqr_ws.supports_vietqr is True

            order_delivered_qr = orders_by_code["DH-2026-QR02"]
            assert order_delivered_qr.payment_method == RetailPaymentMethod.BANK_TRANSFER.value
            assert order_delivered_qr.status == RetailOrderStatus.DELIVERED.value
            assert order_delivered_qr.payment_status == RetailPaymentStatus.PAID.value
            assert order_delivered_qr.payment_reference is not None
            assert order_delivered_qr.paid_at is not None
            qr_items = db.scalars(
                select(RetailOrderItem).where(RetailOrderItem.order_id == order_delivered_qr.id)
            ).all()
            assert any(item.batch_id == bt026.id for item in qr_items)

            order_cod = orders_by_code["DH-2026-CD03"]
            assert order_cod.payment_method == RetailPaymentMethod.COD.value
            assert order_cod.status == RetailOrderStatus.PENDING.value
            assert order_cod.payment_status == RetailPaymentStatus.UNPAID.value

            # Visit bookings (pending, confirmed, completed)
            bookings = db.scalars(select(VisitBooking)).all()
            assert len(bookings) == 3
            bookings_by_code = {b.booking_code: b for b in bookings}
            an_gom_ws = next(ws for ws in workshops if ws.slug == "xuong-an-gom")
            gom_moc_ws = next(ws for ws in workshops if ws.slug == "gom-moc")
            assert bookings_by_code["TV-2026-AG01"].status == "pending"
            assert bookings_by_code["TV-2026-AG01"].workshop_id == an_gom_ws.id
            assert bookings_by_code["TV-2026-AG02"].status == "confirmed"
            assert bookings_by_code["TV-2026-AG02"].workshop_id == an_gom_ws.id
            assert bookings_by_code["TV-2026-GM03"].status == "completed"
            assert bookings_by_code["TV-2026-GM03"].workshop_id == gom_moc_ws.id

            rfq026 = db.scalar(select(Rfq).where(Rfq.rfq_code == "RFQ-026"))
            assert rfq026 is not None
            assert rfq026.quantity == 5000
            assert rfq026.attachment_path is not None
            assert rfq026.attachment_filename is not None
            assert rfq026.attachment_mime == "image/png"
            logo_bytes = (Path(settings.rfq_attachment_root) / rfq026.attachment_path).read_bytes()
            assert validate_logo(rfq026.attachment_filename, rfq026.attachment_mime, logo_bytes)

            bids_026 = db.scalars(select(RfqBid).where(RfqBid.rfq_id == rfq026.id)).all()
            assert len(bids_026) == 3
            plan = optimize_rfq_allocations(
                rfq026.quantity,
                [
                    BidInput(
                        workshop_id=b.workshop_id,
                        unit_price_vnd=b.unit_price_vnd,
                        max_quantity=b.max_quantity,
                        lead_time_days=b.lead_time_days,
                    )
                    for b in bids_026
                ],
                mode="lowest_cost",
            )
            assert plan.is_sufficient is True
            assert plan.total_cost_vnd == 238_000_000

            rfq027 = db.scalar(select(Rfq).where(Rfq.rfq_code == "RFQ-027"))
            assert rfq027 is not None
            assert rfq027.status == RfqStatus.IN_PRODUCTION.value
            allocs_027 = db.scalars(
                select(RfqAllocation).where(RfqAllocation.rfq_id == rfq027.id)
            ).all()
            assert sorted(a.completed_quantity for a in allocs_027) == [600, 800, 1200]
            assert all(a.production_batch_id is not None for a in allocs_027)
            logs_027 = db.scalars(
                select(RfqActivityLog).where(RfqActivityLog.rfq_id == rfq027.id)
            ).all()
            assert len(logs_027) >= 3

            # Community posts (public & internal, including pinned power schedule)
            posts = db.scalars(select(CommunityPost)).all()
            assert len(posts) == 6
            assert any(
                p.visibility == CommunityPostVisibility.INTERNAL.value and p.is_pinned
                for p in posts
            )
            assert any(p.visibility == CommunityPostVisibility.PUBLIC.value for p in posts)

            # Administrative naming accuracy across all text columns
            all_texts = [
                *(ws.name_vi for ws in workshops),
                *(ws.history_vi for ws in workshops),
                *(p.description_vi for p in products),
                *(post.content_vi for post in posts),
                *(r.description_vi for r in rfqs),
                *(o.shipping_address for o in retail_orders),
                *(b.notes or "" for b in bookings),
                *(b.artisan_note or "" for b in bookings),
            ]
            for text in all_texts:
                assert "Gia Lâm" not in text
                assert "Thôn Bát Tràng" not in text
    finally:
        engine.dispose()


def test_seeded_core_pages_render_http_200_bilingual(
    clean_auth_db: str,
    make_client: ClientFactory,
    tmp_path: Path,
) -> None:
    from app.seed import seed_demo_data

    settings = _make_seed_settings(clean_auth_db, tmp_path)
    engine = create_engine(clean_auth_db)
    try:
        with Session(engine) as db:
            seed_demo_data(db, settings)
    finally:
        engine.dispose()

    with make_client() as client:
        for path in (
            "/",
            "/xuong",
            "/xuong/xuong-an-gom",
            "/kham-pha",
            "/san-pham/bo-coc-men-lam-an-gom",
            "/ban-do",
            "/truy-xuat",
            "/lo-gom/BT-026",
            "/api/batches/BT-026/qr",
            "/dat-lich/TV-2026-AG02",
            "/tin-lang-nghe",
        ):
            resp = client.get(path)
            assert resp.status_code == 200, f"GET {path} returned {resp.status_code}"

        booking_qr = client.get("/api/bookings/TV-2026-AG02/qr")
        assert booking_qr.status_code == 200
        assert booking_qr.headers["content-type"].startswith("image/png")

        # Authenticated role smoke checks
        login_admin = client.post(
            "/api/auth/login",
            json={"email": "admin@vcraft.vn", "password": "AdminPass2026!"},
        )
        assert login_admin.status_code == 200
        for path in (
            "/quan-tri",
            "/quan-tri/don-hang",
            "/quan-tri/dieu-phoi",
            "/quan-tri/nhat-ky",
            "/don-hang/DH-2026-VQ01",
        ):
            assert client.get(path).status_code == 200, f"Admin GET {path} failed"
        assert client.post("/api/auth/logout").status_code == 200

        login_artisan = client.post(
            "/api/auth/login",
            json={"email": "angom@vcraft.vn", "password": "ArtisanPass2026!"},
        )
        assert login_artisan.status_code == 200
        for path in (
            "/nghe-nhan",
            "/nghe-nhan/don-hang",
            "/nghe-nhan/lich-tham-quan",
            "/don-hang/DH-2026-CD03",
        ):
            assert client.get(path).status_code == 200, f"Artisan GET {path} failed"
        assert client.post("/api/auth/logout").status_code == 200

        login_buyer = client.post(
            "/api/auth/login",
            json={"email": "buyer@vcraft.vn", "password": "BuyerPass2026!"},
        )
        assert login_buyer.status_code == 200
        assert client.get("/don-hang").status_code == 200
        assert client.get("/don-hang/DH-2026-VQ01").status_code == 200
        vietqr_resp = client.get("/api/orders/DH-2026-VQ01/vietqr")
        assert vietqr_resp.status_code == 200
        assert vietqr_resp.headers["content-type"].startswith("image/png")
        delivered_resp = client.get("/don-hang/DH-2026-QR02")
        assert delivered_resp.status_code == 200
        assert "BT-026" in delivered_resp.text

        rfq_resp = client.get("/yeu-cau-bao-gia/RFQ-026")
        assert rfq_resp.status_code == 200
        assert "238.000.000" in rfq_resp.text

        rfq_late_resp = client.get("/yeu-cau-bao-gia/RFQ-029")
        assert rfq_late_resp.status_code == 200
        assert re.search(r"Vượt\s+hạn", rfq_late_resp.text) is not None

        # Bilingual EN smoke check on new public routes
        assert client.post("/lang", data={"lang": "en"}, follow_redirects=False).status_code in (
            302,
            303,
        )
        for path in ("/truy-xuat", "/dat-lich/TV-2026-AG02"):
            en_resp = client.get(path)
            assert en_resp.status_code == 200, f"EN GET {path} returned {en_resp.status_code}"
