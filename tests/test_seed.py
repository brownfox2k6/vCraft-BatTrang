"""Integration tests for idempotent bilingual Bát Tràng demo seeding (#33)."""

import json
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
from app.models.rfq import (
    Rfq,
    RfqActivityLog,
    RfqAllocation,
    RfqBid,
    RfqStatus,
    RfqTarget,
)
from app.models.workshop import (
    Workshop,
    WorkshopApplication,
    WorkshopApplicationStatus,
    WorkshopMedia,
)
from app.services.rfq_attachment import validate_logo
from app.services.rfq_optimizer import BidInput, optimize_rfq_allocations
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
    migrated_test_db: str,
    tmp_path: Path,
) -> None:
    from app.seed import seed_demo_data

    settings = _make_seed_settings(migrated_test_db, tmp_path)
    engine = create_engine(migrated_test_db)
    try:
        with Session(engine) as db:
            first_summary = seed_demo_data(db, settings)
            counts_first = _table_counts(db)

        with Session(engine) as db:
            second_summary = seed_demo_data(db, settings)
            counts_second = _table_counts(db)

            assert counts_second == counts_first
            assert second_summary.workshops == first_summary.workshops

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

            # RFQs spanning bidding (RFQ-026), in_production (RFQ-027), draft, delivered
            rfqs = db.scalars(select(Rfq)).all()
            assert len(rfqs) == 4
            statuses = {r.status for r in rfqs}
            assert {
                RfqStatus.BIDDING.value,
                RfqStatus.IN_PRODUCTION.value,
                RfqStatus.DRAFT.value,
                RfqStatus.DELIVERED.value,
            }.issubset(statuses)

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
            ]
            for text in all_texts:
                assert "Gia Lâm" not in text
                assert "Thôn Bát Tràng" not in text
    finally:
        engine.dispose()


def test_seeded_core_pages_render_http_200_bilingual(
    migrated_test_db: str,
    make_client: ClientFactory,
    tmp_path: Path,
) -> None:
    from app.seed import seed_demo_data

    settings = _make_seed_settings(migrated_test_db, tmp_path)
    engine = create_engine(migrated_test_db)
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
            "/lo-gom/BT-026",
            "/api/batches/BT-026/qr",
            "/tin-lang-nghe",
        ):
            resp = client.get(path)
            assert resp.status_code == 200, f"GET {path} returned {resp.status_code}"

        # Authenticated role smoke checks
        login_admin = client.post(
            "/api/auth/login",
            json={"email": "admin@vcraft.vn", "password": "AdminPass2026!"},
        )
        assert login_admin.status_code == 200
        assert client.get("/quan-tri").status_code == 200
        assert client.post("/api/auth/logout").status_code == 200

        login_artisan = client.post(
            "/api/auth/login",
            json={"email": "angom@vcraft.vn", "password": "ArtisanPass2026!"},
        )
        assert login_artisan.status_code == 200
        assert client.get("/nghe-nhan").status_code == 200
        assert client.post("/api/auth/logout").status_code == 200

        login_buyer = client.post(
            "/api/auth/login",
            json={"email": "buyer@vcraft.vn", "password": "BuyerPass2026!"},
        )
        assert login_buyer.status_code == 200
        rfq_resp = client.get("/yeu-cau-bao-gia/RFQ-026")
        assert rfq_resp.status_code == 200
        assert "238.000.000" in rfq_resp.text
