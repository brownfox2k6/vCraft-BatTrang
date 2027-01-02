"""Idempotent CLI seeder for rich bilingual Bát Tràng demo data (#33).

Usage:
    .venv/bin/python -m app.seed
    docker compose exec -T server python -m app.seed
"""

from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory
from app.core.security import Argon2PasswordHasher
from app.i18n.formatting import VIETNAM_TZ
from app.models.auth import User, UserRole
from app.models.batch import (
    BatchMilestone,
    BatchProduct,
    BatchStatus,
    BatchType,
    ProductionBatch,
)
from app.models.community import (
    CommunityPost,
    CommunityPostCategory,
    CommunityPostVisibility,
)
from app.models.media import MediaAsset, MediaCategory
from app.models.product import (
    DEFAULT_CATEGORIES,
    Category,
    GlazeType,
    Product,
    ProductMedia,
)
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
    WorkshopMediaKind,
)
from app.repositories.media_repository import MediaRepository
from app.services.media_service import MediaService, UploadedImage
from app.services.rfq_attachment import validate_logo

ROOT_DIR = Path(__file__).resolve().parent.parent
SEED_ASSETS_DIR = ROOT_DIR / "scripts" / "seed_assets"

ADMIN_PASSWORD = "AdminPass2026!"
BUYER_PASSWORD = "BuyerPass2026!"
ARTISAN_PASSWORD = "ArtisanPass2026!"


@dataclass(frozen=True)
class SeedSummary:
    """Summary counts of records present in the database after running the seeder."""

    users: int
    workshops: int
    pending_applications: int
    products: int
    batches: int
    rfqs: int
    retail_orders: int
    visit_bookings: int
    community_posts: int
    media_assets: int


@dataclass(frozen=True)
class _WorkshopSpec:
    email: str
    full_name: str
    slug: str
    name_vi: str
    name_en: str
    tagline_vi: str
    tagline_en: str
    phone: str
    address_vi: str
    address_en: str
    history_vi: str
    history_en: str
    opening_hours: str
    is_open_now: bool
    has_experience: bool
    experience_desc_vi: str | None
    experience_desc_en: str | None
    latitude: str
    longitude: str
    cover_asset: str
    gallery_assets: tuple[str, ...]
    bank_bin: str | None = None
    bank_account_number: str | None = None
    bank_account_holder: str | None = None


@dataclass(frozen=True)
class _ApplicationSpec:
    code: str
    email: str
    full_name: str
    proposed_slug: str
    name_vi: str
    name_en: str
    tagline_vi: str
    tagline_en: str
    phone: str
    address_vi: str
    address_en: str
    history_vi: str
    history_en: str
    opening_hours: str
    has_experience: bool
    latitude: str
    longitude: str
    cover_asset: str


@dataclass(frozen=True)
class _ProductSpec:
    workshop_slug: str
    category_slug: str
    slug: str
    name_vi: str
    name_en: str
    description_vi: str
    description_en: str
    glaze_type: GlazeType
    price_vnd: int
    dimensions: str
    asset_name: str
    is_featured: bool
    stock_quantity: int = 20
    sale_enabled: bool = True


@dataclass(frozen=True)
class _MilestoneSpec:
    sort_order: int
    milestone_date: date
    title_vi: str
    title_en: str
    description_vi: str
    description_en: str
    asset_name: str


@dataclass(frozen=True)
class _BatchSpec:
    batch_code: str
    workshop_slug: str
    batch_type: BatchType
    title_vi: str
    title_en: str
    quantity: int
    completed_quantity: int
    status: BatchStatus
    completed_at: date | None
    hero_asset: str
    product_slugs: tuple[str, ...]
    milestones: tuple[_MilestoneSpec, ...]


@dataclass(frozen=True)
class _PostSpec:
    slug: str
    category: CommunityPostCategory
    visibility: CommunityPostVisibility
    is_pinned: bool
    title_vi: str
    title_en: str
    summary_vi: str
    summary_en: str
    content_vi: str
    content_en: str
    cover_asset: str | None
    published_at: datetime


@dataclass(frozen=True)
class _OrderLineSpec:
    product: Product
    quantity: int
    batch_id: uuid.UUID | None = None


@dataclass(frozen=True)
class _RetailOrderSpec:
    order_code: str
    payment_method: str
    status: str
    payment_status: str
    payment_reference: str | None
    paid_at: datetime | None
    shipping_fee_vnd: int
    expected_total_vnd: int
    buyer_note: str
    lines: tuple[_OrderLineSpec, ...]


@dataclass(frozen=True)
class _VisitBookingSpec:
    booking_code: str
    workshop: Workshop
    buyer_user: User
    visitor_phone: str
    visit_date: date
    time_slot: str
    guest_count: int
    notes: str
    status: str
    artisan_note: str | None = None


_WORKSHOPS: tuple[_WorkshopSpec, ...] = (
    _WorkshopSpec(
        email="angom@vcraft.vn",
        full_name="Nguyễn Văn An",
        slug="xuong-an-gom",
        name_vi="Xưởng An Gốm",
        name_en="An Gom Ceramic Studio",
        tagline_vi="Gìn giữ đất, thổi hồn men lam truyền thống",
        tagline_en="Preserving clay, breathing life into traditional cobalt glaze",
        phone="0912345001",
        address_vi="Số 18, Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 18, Hamlet 2, Bát Tràng Commune, Hanoi",
        history_vi=(
            "Ba thế hệ nối nghề vuốt tay và vẽ men lam tại Xã Bát Tràng, Thành phố Hà Nội. "
            "Xưởng chú trọng nguyên liệu cao lanh lọc kỹ, nung ở nhiệt độ 1.280°C để giữ độ trong "
            "sâu của lớp men truyền thống và độ bền sử dụng lâu dài."
        ),
        history_en=(
            "Three generations of hand-throwing and cobalt-blue brushwork in Bát Tràng Commune, "
            "Hanoi. The studio refines kaolin clay carefully and fires at 1,280°C for luminous "
            "glaze depth and everyday durability."
        ),
        opening_hours="08:00 - 17:30",
        is_open_now=True,
        has_experience=True,
        experience_desc_vi=(
            "Trải nghiệm vuốt bàn xoay cùng nghệ nhân và tự tay vẽ hoạ tiết men lam lên cốc sứ."
        ),
        experience_desc_en=(
            "Hands-on potter wheel throwing and painting cobalt-blue motifs onto porcelain mugs."
        ),
        latitude="20.975620",
        longitude="105.912850",
        cover_asset="workshop_angom.webp",
        gallery_assets=(
            "milestone_wheel_shaping.webp",
            "milestone_cobalt_glazing.webp",
        ),
        bank_bin="970436",
        bank_account_number="0011002026001",
        bank_account_holder="NGUYEN VAN AN",
    ),
    _WorkshopSpec(
        email="gommoc@vcraft.vn",
        full_name="Trần Minh Mộc",
        slug="gom-moc",
        name_vi="Gốm Mộc",
        name_en="Gom Moc Stoneware",
        tagline_vi="Vẻ đẹp mộc mạc từ đất nung và tro trấu",
        tagline_en="Quiet earthy beauty of raw stoneware and rice-husk ash glaze",
        phone="0912345002",
        address_vi="Số 42, Xóm 3, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 42, Hamlet 3, Bát Tràng Commune, Hanoi",
        history_vi=(
            "Xưởng gia đình chuyên dòng gốm mộc không phủ bóng công nghiệp tại Xã Bát Tràng, "
            "Thành phố Hà Nội. Từng chiếc cốc, ấm trà giữ nguyên vân tay bàn xoay và sắc đất nung "
            "ấm áp phù hợp quán cà phê và không gian tối giản."
        ),
        history_en=(
            "A family stoneware studio in Bát Tràng Commune, Hanoi specializing in unglazed "
            "matte surfaces and ash glazes that retain subtle throwing rings and natural warmth."
        ),
        opening_hours="08:30 - 18:00",
        is_open_now=True,
        has_experience=True,
        experience_desc_vi="Tự tay nặn cốc gốm mộc và khắc hoạ tiết vân đất cùng thợ cả.",
        experience_desc_en="Hand-build raw stoneware mugs and carve tactile textures with potters.",
        latitude="20.977450",
        longitude="105.913680",
        cover_asset="workshop_gommoc.webp",
        gallery_assets=("milestone_clay_prep.webp",),
        bank_bin="970422",
        bank_account_number="0912345002",
        bank_account_holder="TRAN MINH MOC",
    ),
    _WorkshopSpec(
        email="nhagomlam@vcraft.vn",
        full_name="Phạm Thu Hà",
        slug="nha-gom-lam",
        name_vi="Nhà Gốm Lam",
        name_en="Nha Gom Lam Porcelain",
        tagline_vi="Sứ men lam đương đại cho quà tặng và trà đạo",
        tagline_en="Contemporary cobalt porcelain for corporate gifts and tea culture",
        phone="0912345003",
        address_vi="Số 27, Đường Gốm, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 27, Ceramic Road, Bát Tràng Commune, Hanoi",
        history_vi=(
            "Thành lập năm 2012 tại Xã Bát Tràng, Thành phố Hà Nội, Nhà Gốm Lam kết hợp "
            "kỹ thuật vẽ bút lông truyền thống với thiết kế dáng cốc hiện đại đáp ứng các đơn "
            "quà tặng doanh nghiệp số lượng lớn."
        ),
        history_en=(
            "Founded in 2012 in Bát Tràng Commune, Hanoi, Nha Gom Lam pairs traditional brush "
            "painting with clean silhouettes tailored for bespoke corporate gifting."
        ),
        opening_hours="08:00 - 17:30",
        is_open_now=True,
        has_experience=False,
        experience_desc_vi=None,
        experience_desc_en=None,
        latitude="20.976240",
        longitude="105.915420",
        cover_asset="workshop_nhagomlam.webp",
        gallery_assets=("milestone_cobalt_glazing.webp",),
        bank_bin="970418",
        bank_account_number="12010002026003",
        bank_account_holder="PHAM THU HA",
    ),
    _WorkshopSpec(
        email="menran@vcraft.vn",
        full_name="Lê Quang Vinh",
        slug="men-ran-co-gia-truyen",
        name_vi="Xưởng Men Rạn Cổ",
        name_en="Heritage Crackled Glaze Studio",
        tagline_vi="Tinh hoa đồ thờ và lục bình men rạn cổ",
        tagline_en="Timeless altar ceramics and crackled-glaze heirloom vases",
        phone="0912345004",
        address_vi="Số 09, Xóm 1, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 09, Hamlet 1, Bát Tràng Commune, Hanoi",
        history_vi=(
            "Xưởng chuyên phục dựng công thức men rạn cổ Bát Tràng với mạng vân nứt tự nhiên "
            "trên nền men ngà, nổi tiếng với bộ đồ thờ gia tiên và ấm chén bọc đồng thủ công."
        ),
        history_en=(
            "Dedicated to reviving classic Bát Tràng crackled ivory glaze formulas, renowned "
            "for heirloom altar burners, incense jars, and bronze-rimmed teapots."
        ),
        opening_hours="07:30 - 17:00",
        is_open_now=True,
        has_experience=False,
        experience_desc_vi=None,
        experience_desc_en=None,
        latitude="20.978820",
        longitude="105.914810",
        cover_asset="workshop_menran.webp",
        gallery_assets=("milestone_kiln_firing.webp",),
    ),
    _WorkshopSpec(
        email="thanhngoc@vcraft.vn",
        full_name="Vũ Bích Ngọc",
        slug="gom-thanh-ngoc",
        name_vi="Gốm Thanh Ngọc",
        name_en="Thanh Ngoc Celadon Atelier",
        tagline_vi="Men ngọc bích dịu mắt chạm nổi hoa sen",
        tagline_en="Translucent jade celadon carved with delicate lotus motifs",
        phone="0912345005",
        address_vi="Số 55, Xóm 4, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 55, Hamlet 4, Bát Tràng Commune, Hanoi",
        history_vi=(
            "Gốm Thanh Ngọc theo đuổi sắc men ngọc trong trẻo từ khoáng thiên nhiên của vùng "
            "sông Hồng, kết hợp điêu khắc tay nhẹ nhàng trên thân bình hoa và bộ bàn ăn."
        ),
        history_en=(
            "Thanh Ngoc Atelier crafts luminous jade-green celadon glazes paired with subtle "
            "hand-carved relief across floral vases and dining sets."
        ),
        opening_hours="09:00 - 18:00",
        is_open_now=False,
        has_experience=True,
        experience_desc_vi=(
            "Tìm hiểu kỹ thuật khắc chìm hoa văn sen trên đất ướt trước khi tráng men."
        ),
        experience_desc_en=(
            "Learn delicate lotus relief carving on leather-hard clay before glazing."
        ),
        latitude="20.974980",
        longitude="105.915850",
        cover_asset="workshop_thanhngoc.webp",
        gallery_assets=("milestone_wheel_shaping.webp",),
        bank_bin="970407",
        bank_account_number="19032026005005",
        bank_account_holder="VU BICH NGOC",
    ),
    _WorkshopSpec(
        email="hoanggiang@vcraft.vn",
        full_name="Hoàng Đức Giang",
        slug="lo-gom-hoang-giang",
        name_vi="Lò Gốm Hoàng Giang",
        name_en="Hoang Giang Brick Kiln",
        tagline_vi="Men nâu sắt nung lò truyền thống đậm chất cổ",
        tagline_en="Rich iron-brown glazed vessels fired in traditional brick kilns",
        phone="0912345006",
        address_vi="Số 63, Xóm 5, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 63, Hamlet 5, Bát Tràng Commune, Hanoi",
        history_vi=(
            "Sở hữu dãy lò gạch lâu năm tại Xã Bát Tràng, Thành phố Hà Nội, Hoàng Giang gìn giữ "
            "dòng men nâu gụ, chum sành và ấm đất nung giữ nhiệt vượt trội."
        ),
        history_en=(
            "Operating heritage brick kilns in Bát Tràng Commune, Hanoi, Hoang Giang preserves "
            "deep iron-brown glazes, storage jars, and heat-retaining teapots."
        ),
        opening_hours="08:00 - 17:00",
        is_open_now=True,
        has_experience=True,
        experience_desc_vi="Tham quan cấu trúc lò gạch và cách xếp bao nung trước giờ nhóm lò.",
        experience_desc_en=(
            "Tour traditional brick kiln chambers and learn how saggars are stacked."
        ),
        latitude="20.980340",
        longitude="105.914120",
        cover_asset="workshop_hoanggiang.webp",
        gallery_assets=("milestone_kiln_firing.webp",),
    ),
    _WorkshopSpec(
        email="minhkhai@vcraft.vn",
        full_name="Đỗ Minh Khải",
        slug="gom-su-minh-khai",
        name_vi="Gốm Sứ Minh Khải",
        name_en="Minh Khai Fine Ceramics",
        tagline_vi="Bộ bàn ăn sứ vẽ tay đạt chuẩn nhà hàng",
        tagline_en="Hand-painted porcelain tableware crafted for hospitality",
        phone="0912345007",
        address_vi="Số 12, Khu Chợ Gốm, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 12, Ceramic Market Area, Bát Tràng Commune, Hanoi",
        history_vi=(
            "Chuyên sản xuất bát đĩa, khay trà và bình trang trí sứ trắng vẽ hoa cúc xanh tại "
            "Xã Bát Tràng, Thành phố Hà Nội cho các nhà hàng và khách sạn trong nước."
        ),
        history_en=(
            "Produces hand-painted chrysanthemum porcelain dinnerware and display vases in "
            "Bát Tràng Commune, Hanoi for boutique restaurants and hotels."
        ),
        opening_hours="08:30 - 17:30",
        is_open_now=True,
        has_experience=False,
        experience_desc_vi=None,
        experience_desc_en=None,
        latitude="20.974650",
        longitude="105.911420",
        cover_asset="workshop_minhkhai.webp",
        gallery_assets=("workshop_nhagomlam.webp",),
    ),
)

_PENDING_APPLICATIONS: tuple[_ApplicationSpec, ...] = (
    _ApplicationSpec(
        code="HS-2026-001",
        email="pending.dong@vcraft.vn",
        full_name="Bùi Hải Đông",
        proposed_slug="gom-dong-duong",
        name_vi="Gốm Đông Dương",
        name_en="Indochine Ceramics",
        tagline_vi="Đồ trà sứ men ngà vẽ hoạ tiết cổ điển",
        tagline_en="Ivory porcelain tea sets with classic motifs",
        phone="0981112001",
        address_vi="Số 04, Ngõ Chợ, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 04, Market Lane, Bát Tràng Commune, Hanoi",
        history_vi="Hộ gia đình sản xuất ấm chén sứ men ngà từ năm 2016 tại Xã Bát Tràng.",
        history_en="Family porcelain workshop active since 2016 in Bát Tràng Commune.",
        opening_hours="08:00 - 17:00",
        has_experience=True,
        latitude="20.976850",
        longitude="105.911920",
        cover_asset="workshop_angom.webp",
    ),
    _ApplicationSpec(
        code="HS-2026-002",
        email="pending.hoa@vcraft.vn",
        full_name="Nguyễn Thị Hoa",
        proposed_slug="sen-dat-bat-trang",
        name_vi="Sen Đất Bát Tràng",
        name_en="Bat Trang Lotus Clay",
        tagline_vi="Bình hoa gốm mộc điêu khắc tay",
        tagline_en="Hand-carved raw stoneware vases",
        phone="0981112002",
        address_vi="Số 21, Xóm 2, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 21, Hamlet 2, Bát Tràng Commune, Hanoi",
        history_vi="Nhóm nghệ nhân trẻ chuyên bình hoa đất mộc tự nhiên tại Xã Bát Tràng.",
        history_en="Young artisans creating sculpted raw stoneware in Bát Tràng Commune.",
        opening_hours="09:00 - 17:30",
        has_experience=True,
        latitude="20.979420",
        longitude="105.915920",
        cover_asset="workshop_gommoc.webp",
    ),
    _ApplicationSpec(
        code="HS-2026-003",
        email="pending.nam@vcraft.vn",
        full_name="Đinh Hoài Nam",
        proposed_slug="lo-nung-nam-hai",
        name_vi="Lò Nung Nam Hải",
        name_en="Nam Hai Kiln House",
        tagline_vi="Chum sành và bình phong thuỷ men nâu",
        tagline_en="Traditional brown-glazed jars and vessels",
        phone="0981112003",
        address_vi="Số 33, Xóm 5, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 33, Hamlet 5, Bát Tràng Commune, Hanoi",
        history_vi="Gia đình hai đời làm chum sành và bình rượu men nâu tại Xã Bát Tràng.",
        history_en="Second-generation brown-glazed stoneware workshop in Bát Tràng Commune.",
        opening_hours="07:30 - 17:00",
        has_experience=False,
        latitude="20.974420",
        longitude="105.912640",
        cover_asset="workshop_hoanggiang.webp",
    ),
    _ApplicationSpec(
        code="HS-2026-004",
        email="pending.trang@vcraft.vn",
        full_name="Trịnh Quỳnh Trang",
        proposed_slug="tiem-gom-may",
        name_vi="Tiệm Gốm Mây",
        name_en="May Cloud Pottery",
        tagline_vi="Cốc quà tặng và đĩa gốm men lam tối giản",
        tagline_en="Minimalist cobalt-blue gift mugs and plates",
        phone="0981112004",
        address_vi="Số 08, Xóm 4, Xã Bát Tràng, Thành phố Hà Nội",
        address_en="No. 08, Hamlet 4, Bát Tràng Commune, Hanoi",
        history_vi="Tiệm gốm sáng tác cốc quà tặng vẽ tay số lượng vừa tại Xã Bát Tràng.",
        history_en="Small-batch studio crafting hand-painted gift mugs in Bát Tràng Commune.",
        opening_hours="09:00 - 18:00",
        has_experience=True,
        latitude="20.981560",
        longitude="105.915040",
        cover_asset="workshop_thanhngoc.webp",
    ),
)

_PRODUCTS: tuple[_ProductSpec, ...] = (
    # --- Xưởng An Gốm ---
    _ProductSpec(
        "xuong-an-gom",
        "coc-qua-tang",
        "bo-coc-men-lam-an-gom",
        "Bộ cốc men lam vẽ trúc sóng",
        "Hand-Painted Bamboo Cobalt Mugs",
        (
            "Cặp cốc sứ men lam vẽ tay hoạ tiết trúc xanh và sóng nước, nung ở 1.280°C tại Xã "
            "Bát Tràng, Thành phố Hà Nội."
        ),
        (
            "Pair of stoneware mugs painted by hand with cobalt bamboo and waves, kiln-fired at "
            "1,280°C in Bát Tràng Commune, Hanoi."
        ),
        GlazeType.MEN_LAM,
        240_000,
        "Cao 10 cm · 320 ml",
        "product_coc_menlam.webp",
        True,
        36,
    ),
    _ProductSpec(
        "xuong-an-gom",
        "am-chen",
        "am-chen-sen-men-lam-an-gom",
        "Bộ ấm chén hoa sen men lam",
        "Cobalt Lotus Porcelain Tea Set",
        "Ấm và 4 chén sứ vẽ sen lam thủ công, dáng bầu giữ nhiệt tốt trên khay tre đan mộc.",
        "Teapot and four cups adorned with hand-brushed cobalt lotuses on a woven bamboo tray.",
        GlazeType.MEN_LAM,
        680_000,
        "Dung tích ấm 450 ml",
        "product_amchen_menlam.webp",
        True,
        18,
    ),
    _ProductSpec(
        "xuong-an-gom",
        "binh-hoa",
        "binh-sen-men-lam-co-dien",
        "Bình hoa liên hoa men lam cổ điển",
        "Classic Cobalt Lotus Vase",
        "Bình sứ dáng cao vuốt tay, nét vẽ hoa sen men lam thanh thoát trên nền men ngà ấm.",
        (
            "Tall wheel-thrown porcelain vase painted with fluid cobalt lotus stems over warm "
            "ivory glaze."
        ),
        GlazeType.MEN_LAM,
        1_250_000,
        "Cao 36 cm · Đường kính 18 cm",
        "product_binhhoa_menlam.webp",
        True,
        2,
    ),
    _ProductSpec(
        "xuong-an-gom",
        "bat-dia",
        "bo-bat-dia-cuc-lam-an-gom",
        "Bộ bát đĩa hoa cúc men lam",
        "Cobalt Chrysanthemum Tableware Set",
        "Set bát ăn và đĩa bày sứ trắng vẽ viền cúc xanh dịu nhẹ, an toàn cho lò vi sóng.",
        (
            "Porcelain bowls and plates accented with hand-painted cobalt chrysanthemum rims, "
            "microwave safe."
        ),
        GlazeType.MEN_LAM,
        920_000,
        "Bộ 10 món tiêu chuẩn",
        "product_batdia_menlam.webp",
        False,
        14,
    ),
    # --- Gốm Mộc ---
    _ProductSpec(
        "gom-moc",
        "coc-qua-tang",
        "coc-gom-moc-van-tay-ban-xoay",
        "Cốc gốm mộc vân bàn xoay",
        "Raw Wheel-Thrown Stoneware Mug",
        "Cốc đất nung không men bóng, giữ nguyên vết vân tròn tự nhiên của bàn xoay thủ công.",
        "Unglazed terracotta stoneware mug preserving organic finger ridges from the potter wheel.",
        GlazeType.GOM_MOC,
        165_000,
        "Cao 9 cm · 280 ml",
        "product_coc_gommoc.webp",
        True,
        40,
    ),
    _ProductSpec(
        "gom-moc",
        "coc-qua-tang",
        "bo-4-coc-tra-gom-moc",
        "Bộ 4 cốc trà gốm mộc men tro",
        "Set of 4 Ash-Glazed Stoneware Mugs",
        "Bốn chiếc cốc gốm mộc phủ nhẹ lớp tro trấu tự nhiên cho sắc đất trầm ấm.",
        "Four earthy stoneware cups gently kissed with wood-ash glaze for warm natural tones.",
        GlazeType.GOM_MOC,
        590_000,
        "Cao 8.5 cm · 250 ml",
        "product_coc_gommoc.webp",
        False,
        24,
    ),
    _ProductSpec(
        "gom-moc",
        "am-chen",
        "am-tra-dat-nung-gom-moc",
        "Bộ ấm trà đất nung mộc",
        "Rustic Clay Teapot Set",
        "Ấm trà đất cao lanh pha phù sa sông Hồng giúp lưu giữ trọn vẹn hương trà mạn.",
        "Clay teapot blended with Red River silt designed to preserve delicate tea aromas.",
        GlazeType.MEN_NAU,
        740_000,
        "Dung tích ấm 380 ml",
        "product_amchen_menran.webp",
        False,
        16,
    ),
    _ProductSpec(
        "gom-moc",
        "binh-hoa",
        "binh-cam-canh-gom-moc-nau",
        "Bình cắm cành gốm mộc nâu",
        "Earthy Brown Branch Vase",
        "Bình cổ hẹp sắc nâu trầm tôn bật cành đào, cành mận hoặc hoa khô tối giản.",
        "Narrow-neck matte brown vessel suited to minimalist flowering branches and dried stems.",
        GlazeType.MEN_NAU,
        480_000,
        "Cao 24 cm · Đường kính 13 cm",
        "product_binhhoa_menngoc.webp",
        False,
        22,
    ),
    # --- Nhà Gốm Lam ---
    _ProductSpec(
        "nha-gom-lam",
        "coc-qua-tang",
        "coc-qua-tang-doanh-nghiep-men-lam",
        "Cốc sứ quà tặng men lam in logo",
        "Bespoke Corporate Cobalt Gift Mug",
        "Mẫu cốc dáng thẳng tối ưu cho in ấn logo doanh nghiệp kết hợp đường vẽ tay xanh men lam.",
        "Straight-wall ceramic gift mug tailored for custom logo transfers with cobalt accents.",
        GlazeType.MEN_LAM,
        145_000,
        "Cao 9.5 cm · 330 ml",
        "product_coc_menlam.webp",
        True,
        38,
    ),
    _ProductSpec(
        "nha-gom-lam",
        "am-chen",
        "bo-tra-lam-ngoc-nha-gom-lam",
        "Bộ trà Lam Ngọc dáng thanh",
        "Slender Cobalt Tea Service",
        "Thiết kế dáng cao thanh nhã thích hợp làm quà biếu ngoại giao và phòng tiếp khách.",
        "Slender porcelain tea set crafted for refined hospitality spaces and executive gifting.",
        GlazeType.MEN_LAM,
        850_000,
        "Dung tích ấm 500 ml",
        "product_amchen_menlam.webp",
        False,
        12,
    ),
    _ProductSpec(
        "nha-gom-lam",
        "bat-dia",
        "dia-sau-long-hoa-cuc-lam",
        "Đĩa sâu lòng hoạ tiết cúc lam",
        "Deep Cobalt Chrysanthemum Plate",
        "Đĩa sứ thành cao vẽ tay men lam bền màu, không chứa chì, dễ vệ sinh hằng ngày.",
        "Lead-free deep serving plate with underglaze cobalt chrysanthemum rim brushwork.",
        GlazeType.MEN_LAM,
        290_000,
        "Đường kính 22 cm",
        "product_batdia_menlam.webp",
        False,
        32,
    ),
    _ProductSpec(
        "nha-gom-lam",
        "binh-hoa",
        "binh-hoa-gom-lam-dang-bau",
        "Bình hoa men lam dáng bầu",
        "Cobalt Glaze Rounded Vase",
        "Thân bình tròn đầy vẽ hoa sen cổ điển, điểm nhấn tinh tế trên bàn trà hoặc kệ sách.",
        "Full-bellied porcelain vase painted in classic cobalt lotus lines for shelves or tables.",
        GlazeType.MEN_LAM,
        890_000,
        "Cao 26 cm · Đường kính 17 cm",
        "product_binhhoa_menlam.webp",
        False,
        15,
    ),
    # --- Xưởng Men Rạn Cổ ---
    _ProductSpec(
        "men-ran-co-gia-truyen",
        "do-tho",
        "lu-huong-men-ran-co-bat-trang",
        "Lư hương men rạn cổ đắp nổi",
        "Crackled Glaze Altar Incense Burner",
        "Lư hương men rạn ngà thủ công đắp nổi hoạ tiết lưỡng long và mây cổ trên đế gỗ hương.",
        "Traditional crackled-glaze incense burner with raised cloud relief on a rosewood stand.",
        GlazeType.MEN_RAN,
        2_850_000,
        "Cao 28 cm · Đường kính 20 cm",
        "product_dotho_menran.webp",
        True,
        10,
    ),
    _ProductSpec(
        "men-ran-co-gia-truyen",
        "am-chen",
        "am-chen-men-ran-vien-dong",
        "Bộ ấm chén men rạn viền nâu đồng",
        "Bronze-Rimmed Crackled Tea Set",
        "Sắc men rạn nứt đều tự nhiên đi kèm viền miệng nâu đồng trầm ấm trên khay gỗ óc chó.",
        "Naturally crackled ivory glaze tea set finished with warm bronze-brown rims.",
        GlazeType.MEN_RAN,
        960_000,
        "Dung tích ấm 420 ml",
        "product_amchen_menran.webp",
        True,
        3,
    ),
    _ProductSpec(
        "men-ran-co-gia-truyen",
        "do-tho",
        "choe-tho-men-ran-nga-co",
        "Choé thờ men rạn ngà cổ",
        "Crackled Ivory Altar Offering Jar",
        "Cặp choé sứ thờ men rạn chế tác kỹ lưỡng, nắp khít giữ hương và vẽ hoa văn truyền thống.",
        "Hand-thrown crackled ivory offering jar with fitted lid and subtle heritage brushwork.",
        GlazeType.MEN_RAN,
        1_450_000,
        "Cao 24 cm · Đường kính 14 cm",
        "product_dotho_menran.webp",
        False,
        12,
    ),
    _ProductSpec(
        "men-ran-co-gia-truyen",
        "binh-hoa",
        "binh-men-ran-co-tich-luu-ly",
        "Bình hút lộc men rạn cổ",
        "Crackled Glaze Heritage Vase",
        "Bình trưng bày men rạn cổ nung hai lửa tạo độ trong bóng và mạng rạn tự nhiên.",
        "Double-fired crackled glaze display vase showcasing fine organic crazing patterns.",
        GlazeType.MEN_RAN,
        1_950_000,
        "Cao 35 cm · Đường kính 21 cm",
        "product_binhhoa_menlam.webp",
        False,
        11,
    ),
    # --- Gốm Thanh Ngọc ---
    _ProductSpec(
        "gom-thanh-ngoc",
        "binh-hoa",
        "binh-hoa-men-ngoc-cham-sen",
        "Bình hoa men ngọc chạm nổi sen",
        "Celadon Jade Lotus Relief Vase",
        "Lớp men ngọc bích trong trẻo phủ lên hoạ tiết cánh sen chạm tay mềm mại.",
        "Translucent jade-green celadon glaze pooled softly over hand-carved lotus petals.",
        GlazeType.MEN_NGOC,
        1_120_000,
        "Cao 30 cm · Đường kính 15 cm",
        "product_binhhoa_menngoc.webp",
        True,
        19,
    ),
    _ProductSpec(
        "gom-thanh-ngoc",
        "am-chen",
        "bo-tra-men-ngoc-xanh-la-ma",
        "Bộ ấm chén men ngọc thanh",
        "Celadon Porcelain Tea Set",
        "Bộ trà sứ men ngọc xanh dịu giúp nổi bật màu nước trà xanh và trà ô long.",
        "Soft celadon porcelain tea ware calibrated to highlight golden and emerald tea liquors.",
        GlazeType.MEN_NGOC,
        890_000,
        "Dung tích ấm 400 ml",
        "product_amchen_menlam.webp",
        False,
        21,
    ),
    _ProductSpec(
        "gom-thanh-ngoc",
        "bat-dia",
        "set-bat-dia-men-ngoc-thanh-nha",
        "Bộ bát đĩa men ngọc tối giản",
        "Minimalist Celadon Dining Set",
        "Bộ đĩa và bát cơm men ngọc mịn sáng, thích hợp không gian bàn ăn Á Đông hiện đại.",
        "Clean-lined celadon bowls and serving plates suited to modern East Asian dining.",
        GlazeType.MEN_NGOC,
        1_180_000,
        "Bộ 12 món gia đình",
        "product_batdia_menlam.webp",
        False,
        13,
    ),
    # --- Lò Gốm Hoàng Giang ---
    _ProductSpec(
        "lo-gom-hoang-giang",
        "do-tho",
        "bat-huong-men-nau-sat-co",
        "Bát hương men nâu sắt truyền thống",
        "Iron-Brown Glazed Incense Bowl",
        "Bát hương gốm dày dặn tráng men nâu sắt nung lò gạch cho sắc độ cổ kính trang nghiêm.",
        "Heavy-walled stoneware incense bowl glazed in deep iron-brown for dignified altars.",
        GlazeType.MEN_NAU,
        1_380_000,
        "Đường kính 20 cm",
        "product_dotho_menran.webp",
        False,
        17,
    ),
    _ProductSpec(
        "lo-gom-hoang-giang",
        "coc-qua-tang",
        "coc-men-nau-dat-nung-hoang-giang",
        "Cốc gốm men nâu hoả biến",
        "Kiln-Fired Iron-Brown Mug",
        "Từng chiếc cốc có sắc chuyển nâu đậm nhạt khác nhau nhờ ngọn lửa lò truyền thống.",
        "Each stoneware mug displays subtle tonal shifts created by the brick kiln atmosphere.",
        GlazeType.MEN_NAU,
        195_000,
        "Cao 9.5 cm · 300 ml",
        "product_coc_gommoc.webp",
        False,
        28,
    ),
    _ProductSpec(
        "lo-gom-hoang-giang",
        "am-chen",
        "am-tra-men-nau-giu-nhiet",
        "Bộ ấm trà men nâu giữ nhiệt",
        "Thermal Iron-Brown Tea Set",
        "Thành gốm dày nung già lửa giữ nóng trà lâu và tay cầm chắc chắn.",
        "Thick high-fired clay walls retain warmth longer with a well-balanced curved handle.",
        GlazeType.MEN_NAU,
        790_000,
        "Dung tích ấm 450 ml",
        "product_amchen_menran.webp",
        False,
        15,
    ),
    # --- Gốm Sứ Minh Khải ---
    _ProductSpec(
        "gom-su-minh-khai",
        "bat-dia",
        "bo-bat-dia-nha-hang-cuc-lam",
        "Bộ bát đĩa sứ nhà hàng hoa cúc lam",
        "Hospitality Cobalt Floral Dinnerware",
        "Dòng sứ chịu va đập tốt dành cho nhà hàng Việt, vẽ viền hoa cúc xanh thanh lịch.",
        "Chip-resistant porcelain dinnerware designed for restaurants with cobalt floral rims.",
        GlazeType.MEN_LAM,
        1_650_000,
        "Bộ 18 món cao cấp",
        "product_batdia_menlam.webp",
        False,
        12,
    ),
    _ProductSpec(
        "gom-su-minh-khai",
        "binh-hoa",
        "binh-gom-khong-gian-sen-lam",
        "Bình sứ trưng bày hoạ tiết trúc sen",
        "Bamboo & Lotus Gallery Vase",
        "Bình gốm khổ lớn trang trí sảnh khách sạn và không gian tiếp khách văn hoá.",
        "Statement ceramic vase sized for hotel lobbies and cultural reception interiors.",
        GlazeType.MEN_LAM,
        2_200_000,
        "Cao 45 cm · Đường kính 24 cm",
        "product_binhhoa_menlam.webp",
        False,
        0,
        False,
    ),
)

_EXHIBITION_BATCHES: tuple[_BatchSpec, ...] = (
    _BatchSpec(
        batch_code="BT-026",
        workshop_slug="xuong-an-gom",
        batch_type=BatchType.EXHIBITION,
        title_vi="Bộ cốc men lam",
        title_en="Cobalt-Glaze Mug Collection",
        quantity=500,
        completed_quantity=500,
        status=BatchStatus.COMPLETED,
        completed_at=date(2024, 10, 12),
        hero_asset="milestone_cobalt_glazing.webp",
        product_slugs=("bo-coc-men-lam-an-gom", "am-chen-sen-men-lam-an-gom"),
        milestones=(
            _MilestoneSpec(
                1,
                date(2024, 9, 18),
                "Chọn và nhào đất",
                "Clay selection & kneading",
                (
                    "Sàng lọc đất sét cao lanh, ngâm ủ và nhào kỹ loại bỏ bọt khí tại Xã Bát "
                    "Tràng, Thành phố Hà Nội."
                ),
                (
                    "Kaolin clay is washed, aged, and kneaded thoroughly to remove trapped air "
                    "in Bát Tràng Commune, Hanoi."
                ),
                "milestone_clay_prep.webp",
            ),
            _MilestoneSpec(
                2,
                date(2024, 9, 24),
                "Tạo dáng thủ công",
                "Hand-throwing on the wheel",
                (
                    "Nghệ nhân vuốt từng thân cốc trên bàn xoay thủ công, tiện chân và gắn quai "
                    "cân đối."
                ),
                (
                    "Artisans hand-throw each mug body on the wheel, trim the foot ring, and "
                    "attach balanced handles."
                ),
                "milestone_wheel_shaping.webp",
            ),
            _MilestoneSpec(
                3,
                date(2024, 10, 2),
                "Vẽ men lam",
                "Cobalt-blue brushwork & glazing",
                (
                    "Vẽ tay hoạ tiết trúc sóng bằng bút lông rồi nhúng men trong đều trước khi "
                    "phơi ráo."
                ),
                (
                    "Bamboo and wave motifs are brush-painted with cobalt oxide before clear "
                    "glaze dipping."
                ),
                "milestone_cobalt_glazing.webp",
            ),
            _MilestoneSpec(
                4,
                date(2024, 10, 12),
                "Nung và kiểm tra",
                "Kiln firing & quality check",
                (
                    "Nung ở 1.280°C suốt 14 giờ, để nguội chậm và kiểm tra độ trong men, tiếng "
                    "gõ thanh."
                ),
                (
                    "Fired at 1,280°C for 14 hours, cooled slowly, and inspected for glaze "
                    "clarity and ring tone."
                ),
                "milestone_kiln_firing.webp",
            ),
        ),
    ),
    _BatchSpec(
        batch_code="BT-027",
        workshop_slug="gom-moc",
        batch_type=BatchType.EXHIBITION,
        title_vi="Cốc gốm mộc men tro",
        title_en="Wood-Ash Raw Stoneware Mugs",
        quantity=300,
        completed_quantity=300,
        status=BatchStatus.COMPLETED,
        completed_at=date(2025, 2, 18),
        hero_asset="workshop_gommoc.webp",
        product_slugs=("coc-gom-moc-van-tay-ban-xoay", "bo-4-coc-tra-gom-moc"),
        milestones=(
            _MilestoneSpec(
                1,
                date(2025, 1, 25),
                "Luyện đất thô",
                "Coarse clay preparation",
                "Trộn đất sét vùng sông Hồng để tạo hạt mộc tự nhiên và độ giữ nhiệt tốt.",
                "Blended Red River clay creates tactile speckle and natural thermal retention.",
                "milestone_clay_prep.webp",
            ),
            _MilestoneSpec(
                2,
                date(2025, 2, 5),
                "Vuốt bàn xoay giữ vân",
                "Expressive wheel throwing",
                "Giữ lại các vòng vân tay trên thành cốc tạo cảm giác thủ công chân thực.",
                "Throwing rings are intentionally retained for honest tactile craftsmanship.",
                "milestone_wheel_shaping.webp",
            ),
            _MilestoneSpec(
                3,
                date(2025, 2, 18),
                "Ra lò và tuyển chọn",
                "Kiln unloading & sorting",
                "Hoàn tất nung 1.250°C, tuyển chọn 300 sản phẩm sắc đất đồng đều.",
                "Completed 1,250°C firing and selected 300 evenly toned stoneware pieces.",
                "milestone_kiln_firing.webp",
            ),
        ),
    ),
    _BatchSpec(
        batch_code="BT-028",
        workshop_slug="nha-gom-lam",
        batch_type=BatchType.EXHIBITION,
        title_vi="Bình hoa men lam dáng bầu",
        title_en="Rounded Cobalt Vase Edition",
        quantity=120,
        completed_quantity=90,
        status=BatchStatus.FIRING,
        completed_at=None,
        hero_asset="workshop_nhagomlam.webp",
        product_slugs=("binh-hoa-gom-lam-dang-bau",),
        milestones=(
            _MilestoneSpec(
                1,
                date(2026, 11, 20),
                "Vẽ sen lam hoàn chỉnh",
                "Finished cobalt lotus painting",
                "Hoàn thiện nét vẽ tay trên 120 phôi bình sứ trắng trước khi đưa vào lò.",
                "Hand-brushed lotus motifs completed across 120 bisque vases before firing.",
                "milestone_cobalt_glazing.webp",
            ),
        ),
    ),
    _BatchSpec(
        batch_code="BT-029",
        workshop_slug="men-ran-co-gia-truyen",
        batch_type=BatchType.EXHIBITION,
        title_vi="Bộ ấm chén men rạn cổ",
        title_en="Crackled Ivory Tea Ware Batch",
        quantity=80,
        completed_quantity=80,
        status=BatchStatus.COMPLETED,
        completed_at=date(2026, 9, 30),
        hero_asset="workshop_menran.webp",
        product_slugs=("am-chen-men-ran-vien-dong", "lu-huong-men-ran-co-bat-trang"),
        milestones=(
            _MilestoneSpec(
                1,
                date(2026, 9, 10),
                "Tráng men rạn ngà",
                "Applying crackled ivory glaze",
                "Nhúng lớp men ngà cổ truyền rồi kẻ viền nâu đồng quanh miệng ấm và chén.",
                "Ivory glaze dipped evenly and rimmed with bronze-brown oxide.",
                "milestone_cobalt_glazing.webp",
            ),
            _MilestoneSpec(
                2,
                date(2026, 9, 30),
                "Tạo vân rạn tự nhiên",
                "Natural crazing after cooling",
                "Sau khi ra lò, dùng nước trà đậm làm nổi bật mạng vân rạn cổ sắc nét.",
                "Tea staining reveals delicate classic crackle networks across every piece.",
                "milestone_kiln_firing.webp",
            ),
        ),
    ),
    _BatchSpec(
        batch_code="BT-030",
        workshop_slug="gom-thanh-ngoc",
        batch_type=BatchType.EXHIBITION,
        title_vi="Bình hoa men ngọc chạm sen",
        title_en="Celadon Lotus Vase Run",
        quantity=60,
        completed_quantity=40,
        status=BatchStatus.GLAZING,
        completed_at=None,
        hero_asset="workshop_thanhngoc.webp",
        product_slugs=("binh-hoa-men-ngoc-cham-sen",),
        milestones=(
            _MilestoneSpec(
                1,
                date(2026, 12, 2),
                "Khắc nổi cánh sen",
                "Carving lotus petal relief",
                "Tạo nét chạm mềm mại trên thân bình ẩm trước khi phủ men ngọc bích.",
                "Lotus petals softly carved on leather-hard porcelain prior to celadon glazing.",
                "milestone_wheel_shaping.webp",
            ),
        ),
    ),
    _BatchSpec(
        batch_code="BT-031",
        workshop_slug="lo-gom-hoang-giang",
        batch_type=BatchType.EXHIBITION,
        title_vi="Cốc men nâu hoả biến",
        title_en="Brick-Kiln Iron-Brown Mugs",
        quantity=200,
        completed_quantity=120,
        status=BatchStatus.SHAPING,
        completed_at=None,
        hero_asset="workshop_hoanggiang.webp",
        product_slugs=("coc-men-nau-dat-nung-hoang-giang",),
        milestones=(
            _MilestoneSpec(
                1,
                date(2026, 12, 8),
                "Sơ chế đất giàu sắt",
                "Iron-rich clay conditioning",
                "Phối trộn đất sét và oxit sắt tự nhiên chuẩn bị cho mẻ lò cuối năm.",
                "Conditioning iron-rich clay bodies ahead of the year-end kiln firing.",
                "milestone_clay_prep.webp",
            ),
        ),
    ),
)

_COMMUNITY_POSTS: tuple[_PostSpec, ...] = (
    _PostSpec(
        slug="lich-bao-tri-dien-thang-12-2026",
        category=CommunityPostCategory.POWER_SCHEDULE,
        visibility=CommunityPostVisibility.INTERNAL,
        is_pinned=True,
        title_vi="Lịch bảo trì điện định kỳ khu lò nung Xã Bát Tràng",
        title_en="Scheduled electrical maintenance for Bát Tràng kiln zones",
        summary_vi=(
            "Ban Quản lý thông báo kế hoạch tạm ngắt điện ngắn hạn sáng thứ Năm để kiểm tra "
            "trạm biến áp."
        ),
        summary_en=(
            "Short Thursday morning outage notice for transformer inspection in the kiln quarter."
        ),
        content_vi=(
            "Kính gửi các hộ xưởng tại Xã Bát Tràng, Thành phố Hà Nội.\n\n"
            "Điện lực địa phương sẽ bảo trì trạm biến áp phục vụ cụm Xóm 2 và Xóm 3 từ "
            "07:30 đến 10:30 thứ Năm tuần tới. Các xưởng có kế hoạch đóng lò điện vui lòng "
            "sắp xếp lịch nung trước hoặc chuyển sang ca chiều để bảo đảm chất lượng men."
        ),
        content_en=(
            "Dear workshops in Bát Tràng Commune, Hanoi.\n\n"
            "The local utility will perform scheduled transformer maintenance serving Hamlets 2 "
            "and 3 from 07:30 to 10:30 next Thursday. Please adjust electric kiln firings "
            "accordingly to protect glaze quality."
        ),
        cover_asset=None,
        published_at=datetime(2026, 12, 20, 8, 0, tzinfo=UTC),
    ),
    _PostSpec(
        slug="le-hoi-gom-su-xuan-bat-trang-2027",
        category=CommunityPostCategory.EVENT,
        visibility=CommunityPostVisibility.PUBLIC,
        is_pinned=True,
        title_vi="Lễ hội Triển lãm Gốm Sứ Xuân Xã Bát Tràng 2027",
        title_en="Bát Tràng Spring Ceramic Exhibition Festival 2027",
        summary_vi=(
            "Hơn 40 gian hàng nghệ nhân mở cửa đón khách tham quan, trải nghiệm bàn xoay và xem "
            "lò nung."
        ),
        summary_en=(
            "Over 40 artisan booths welcome visitors with wheel-throwing sessions and kiln tours."
        ),
        content_vi=(
            "Mùa xuân này, Ban Quản lý Làng gốm tổ chức không gian trưng bày ngoài trời ngay "
            "trung tâm Xã Bát Tràng, Thành phố Hà Nội. Du khách có thể trực tiếp quét mã QR "
            "trên từng lô gốm triển lãm để theo dõi câu chuyện chế tác của từng gia đình nghệ nhân."
        ),
        content_en=(
            "This spring the Management Board hosts an open-air exhibition in central Bát Tràng "
            "Commune, Hanoi. Visitors can scan QR labels on every display batch to read the "
            "provenance story behind each artisan family."
        ),
        cover_asset="news_festival.webp",
        published_at=datetime(2026, 12, 18, 9, 0, tzinfo=UTC),
    ),
    _PostSpec(
        slug="cap-nhat-gia-cao-lanh-va-oxit-cobalt-quy-4",
        category=CommunityPostCategory.MATERIAL_PRICE,
        visibility=CommunityPostVisibility.PUBLIC,
        is_pinned=False,
        title_vi="Cập nhật giá đất cao lanh và oxit cobalt quý 4/2026",
        title_en="Q4 2026 kaolin clay and cobalt oxide reference prices",
        summary_vi=(
            "Mức giá đất cao lanh lọc tinh ổn định; bột màu men lam nhập khẩu giữ đà tăng nhẹ 3%."
        ),
        summary_en=(
            "Refined kaolin clay stays stable while imported cobalt oxide rose modestly by 3%."
        ),
        content_vi=(
            "Theo tổng hợp từ các nhà cung cấp nguyên liệu phục vụ Xã Bát Tràng, Thành phố Hà Nội, "
            "nguồn đất cao lanh sạch vụ cuối năm dồi dào giúp giá đầu vào ổn định. Các xưởng nhận "
            "đơn báo giá số lượng lớn nên chốt sớm nguyên liệu men lam để giữ đơn giá tối ưu."
        ),
        content_en=(
            "Suppliers serving Bát Tràng Commune, Hanoi report ample refined kaolin clay supply "
            "for year-end production. Workshops quoting large corporate orders are encouraged "
            "to lock in cobalt pigment stock early."
        ),
        cover_asset="news_materials.webp",
        published_at=datetime(2026, 12, 12, 8, 30, tzinfo=UTC),
    ),
    _PostSpec(
        slug="chinh-sach-ho-tro-tem-qr-truy-xuat-lo-gom",
        category=CommunityPostCategory.POLICY,
        visibility=CommunityPostVisibility.PUBLIC,
        is_pinned=False,
        title_vi="Hỗ trợ chuẩn hoá tem QR truy xuất nguồn gốc cho hộ xưởng",
        title_en="Support program for standardized QR provenance batch labels",
        summary_vi=(
            "Các xưởng đã xác minh trên vCraft được hướng dẫn in tem lô QR miễn phí đợt đầu."
        ),
        summary_en=(
            "Verified workshops on vCraft receive free guidance and initial batch QR templates."
        ),
        content_vi=(
            "Nhằm bảo vệ thương hiệu gốm thủ công tại Xã Bát Tràng, Thành phố Hà Nội, "
            "Ban Quản lý triển khai chương trình chuẩn hoá tem QR gắn trực tiếp trên từng lô "
            "xuất xưởng, giúp du khách xác thực nguồn gốc và kết nối lại với xưởng nghệ nhân."
        ),
        content_en=(
            "To protect authentic craft provenance in Bát Tràng Commune, Hanoi, the Management "
            "Board is rolling out standardized QR batch labels linking directly to kiln logs "
            "and verified artisan workshop profiles."
        ),
        cover_asset="workshop_angom.webp",
        published_at=datetime(2026, 12, 5, 10, 0, tzinfo=UTC),
    ),
    _PostSpec(
        slug="tap-huan-chup-anh-san-pham-gom-thu-cong",
        category=CommunityPostCategory.EVENT,
        visibility=CommunityPostVisibility.INTERNAL,
        is_pinned=False,
        title_vi="Tập huấn ánh sáng chụp ảnh tác phẩm cho nghệ nhân",
        title_en="Natural-light ceramic photography workshop for artisans",
        summary_vi=(
            "Buổi hướng dẫn thực hành chụp ảnh sản phẩm chuẩn triển lãm bằng điện thoại vào "
            "sáng thứ Bảy."
        ),
        summary_en="Saturday hands-on session on capturing gallery-grade ceramic photos by phone.",
        content_vi=(
            "Mời đại diện các xưởng đã xác minh tham gia buổi chia sẻ bố cục và ánh sáng cửa sổ "
            "giúp tác phẩm gốm hiển thị chân thực màu men trên trang triển lãm số vCraft."
        ),
        content_en=(
            "Verified workshop owners are invited to a practical session on window lighting "
            "and composition so ceramic glazes read accurately on the vCraft digital exhibition."
        ),
        cover_asset="workshop_thanhngoc.webp",
        published_at=datetime(2026, 11, 29, 14, 0, tzinfo=UTC),
    ),
    _PostSpec(
        slug="lo-trinh-chuyen-doi-lo-gas-tiet-kiem-nang-luong",
        category=CommunityPostCategory.POLICY,
        visibility=CommunityPostVisibility.PUBLIC,
        is_pinned=False,
        title_vi="Khuyến khích chuyển đổi lò nung khí đốt sạch tại làng nghề",
        title_en="Encouraging cleaner kiln upgrades across the craft village",
        summary_vi=(
            "Nhiều hộ gia đình giảm hơn 35% phát thải khói bụi nhờ cải tiến buồng đốt tiết kiệm "
            "nhiên liệu."
        ),
        summary_en=(
            "Local households cut particulate emissions by over 35% through modern kiln retrofits."
        ),
        content_vi=(
            "Song hành cùng việc bảo tồn nét đẹp truyền thống, cộng đồng nghệ nhân Xã Bát Tràng, "
            "Thành phố Hà Nội đang tích cực áp dụng công nghệ lò nung kín giúp giữ ổn định nhiệt "
            "độ và cải thiện môi trường sống quanh bờ sông Hồng."
        ),
        content_en=(
            "Alongside preserving traditional aesthetics, artisans in Bát Tràng Commune, Hanoi "
            "are adopting clean-burning kilns that stabilize firing curves and protect air quality "
            "along the Red River."
        ),
        cover_asset="milestone_kiln_firing.webp",
        published_at=datetime(2026, 11, 20, 9, 30, tzinfo=UTC),
    ),
)


def _get_or_create_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    password_hash: str,
    role: UserRole,
    is_active: bool,
) -> User:
    normalized = email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized))
    if existing is not None:
        return existing
    user = User(
        id=uuid.uuid4(),
        email=normalized,
        full_name=full_name,
        password_hash=password_hash,
        role=role.value,
        is_active=is_active,
    )
    db.add(user)
    db.flush()
    return user


def _get_or_create_media_asset(
    db: Session,
    settings: Settings,
    cache: dict[tuple[str, str], MediaAsset],
    *,
    filename: str,
    category: MediaCategory,
    owner_user_id: uuid.UUID,
) -> MediaAsset:
    key = (category.value, filename)
    media_root = Path(settings.media_root).resolve()
    cached = cache.get(key)
    if cached is not None and (media_root / cached.large_path).is_file():
        return cached

    existing_rows = db.scalars(
        select(MediaAsset).where(
            MediaAsset.category == category.value,
            MediaAsset.original_filename == filename,
        )
    ).all()
    for existing in existing_rows:
        if (media_root / existing.large_path).is_file():
            cache[key] = existing
            return existing

    src_path = SEED_ASSETS_DIR / filename
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing seed asset photo: {src_path}")

    media_service = MediaService(MediaRepository(db), settings)
    items = media_service.process_and_store_images(
        [UploadedImage(filename=filename, content=src_path.read_bytes())],
        category=category.value,
        owner_user_id=owner_user_id,
    )
    created = db.get(MediaAsset, items[0].id)
    if created is None:
        raise RuntimeError(f"Failed to reload seeded MediaAsset for {filename}")
    cache[key] = created
    return created


def _ensure_workshop_media(
    db: Session,
    *,
    workshop_id: uuid.UUID,
    asset_id: uuid.UUID,
    kind: WorkshopMediaKind,
    sort_order: int,
) -> None:
    existing = db.scalar(
        select(WorkshopMedia).where(
            WorkshopMedia.workshop_id == workshop_id,
            WorkshopMedia.media_asset_id == asset_id,
            WorkshopMedia.kind == kind.value,
        )
    )
    if existing is None:
        db.add(
            WorkshopMedia(
                id=uuid.uuid4(),
                workshop_id=workshop_id,
                media_asset_id=asset_id,
                kind=kind.value,
                sort_order=sort_order,
            )
        )


def _ensure_categories(db: Session) -> dict[str, Category]:
    categories: dict[str, Category] = {}
    for cat_id, slug, name_vi, name_en, sort_order in DEFAULT_CATEGORIES:
        existing = db.scalar(select(Category).where(Category.slug == slug))
        if existing is None:
            existing = Category(
                id=cat_id,
                slug=slug,
                name_vi=name_vi,
                name_en=name_en,
                sort_order=sort_order,
            )
            db.add(existing)
            db.flush()
        categories[slug] = existing
    return categories


def _ensure_rfq_logo(settings: Settings, rfq: Rfq) -> None:
    root = Path(settings.rfq_attachment_root).resolve()
    if rfq.attachment_path and (root / rfq.attachment_path).is_file():
        return
    src = SEED_ASSETS_DIR / "rfq_logo_sample.png"
    data = src.read_bytes()
    mime = validate_logo("lotus-sample-logo.png", "image/png", data)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest_name = f"seed_{rfq.rfq_code.lower()}_lotus_logo.png"
    dest = root / dest_name
    if not dest.is_file():
        shutil.copyfile(src, dest)
    rfq.attachment_path = dest_name
    rfq.attachment_filename = "lotus-sample-logo.png"
    rfq.attachment_mime = mime
    rfq.attachment_size_bytes = len(data)


def _ensure_batch(
    db: Session,
    settings: Settings,
    media_cache: dict[tuple[str, str], MediaAsset],
    *,
    spec: _BatchSpec,
    workshop: Workshop,
    products_by_slug: dict[str, Product],
) -> ProductionBatch:
    batch = db.scalar(select(ProductionBatch).where(ProductionBatch.batch_code == spec.batch_code))
    if batch is None:
        hero_asset = _get_or_create_media_asset(
            db,
            settings,
            media_cache,
            filename=spec.hero_asset,
            category=MediaCategory.MILESTONE,
            owner_user_id=workshop.owner_user_id,
        )
        batch = ProductionBatch(
            id=uuid.uuid4(),
            batch_code=spec.batch_code,
            workshop_id=workshop.id,
            batch_type=spec.batch_type.value,
            title_vi=spec.title_vi,
            title_en=spec.title_en,
            quantity=spec.quantity,
            completed_quantity=spec.completed_quantity,
            status=spec.status.value,
            completed_at=spec.completed_at,
            hero_media_id=hero_asset.id,
        )
        db.add(batch)
        db.flush()

    for p_slug in spec.product_slugs:
        product = products_by_slug.get(p_slug)
        if product is None:
            continue
        link = db.scalar(
            select(BatchProduct).where(
                BatchProduct.batch_id == batch.id,
                BatchProduct.product_id == product.id,
            )
        )
        if link is None:
            db.add(BatchProduct(batch_id=batch.id, product_id=product.id))

    for ms in spec.milestones:
        existing_ms = db.scalar(
            select(BatchMilestone).where(
                BatchMilestone.batch_id == batch.id,
                BatchMilestone.sort_order == ms.sort_order,
            )
        )
        if existing_ms is None:
            ms_asset = _get_or_create_media_asset(
                db,
                settings,
                media_cache,
                filename=ms.asset_name,
                category=MediaCategory.MILESTONE,
                owner_user_id=workshop.owner_user_id,
            )
            db.add(
                BatchMilestone(
                    id=uuid.uuid4(),
                    batch_id=batch.id,
                    milestone_date=ms.milestone_date,
                    title_vi=ms.title_vi,
                    title_en=ms.title_en,
                    description_vi=ms.description_vi,
                    description_en=ms.description_en,
                    media_asset_id=ms_asset.id,
                    sort_order=ms.sort_order,
                )
            )
    db.flush()
    return batch


def _ensure_rfq_target(db: Session, *, rfq_id: uuid.UUID, workshop_id: uuid.UUID) -> None:
    existing = db.scalar(
        select(RfqTarget).where(
            RfqTarget.rfq_id == rfq_id,
            RfqTarget.workshop_id == workshop_id,
        )
    )
    if existing is None:
        db.add(RfqTarget(id=uuid.uuid4(), rfq_id=rfq_id, workshop_id=workshop_id))


def _ensure_rfq_bid(
    db: Session,
    *,
    rfq_id: uuid.UUID,
    workshop_id: uuid.UUID,
    unit_price_vnd: int,
    max_quantity: int,
    lead_time_days: int,
    notes_vi: str,
    notes_en: str,
    status: str = "active",
) -> RfqBid:
    existing = db.scalar(
        select(RfqBid).where(
            RfqBid.rfq_id == rfq_id,
            RfqBid.workshop_id == workshop_id,
        )
    )
    if existing is not None:
        return existing
    bid = RfqBid(
        id=uuid.uuid4(),
        rfq_id=rfq_id,
        workshop_id=workshop_id,
        unit_price_vnd=unit_price_vnd,
        max_quantity=max_quantity,
        lead_time_days=lead_time_days,
        notes_vi=notes_vi,
        notes_en=notes_en,
        status=status,
    )
    db.add(bid)
    db.flush()
    return bid


def _ensure_rfq_log(
    db: Session,
    *,
    rfq_id: uuid.UUID,
    workshop_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    message_vi: str,
    message_en: str,
    media_asset_id: uuid.UUID | None = None,
) -> None:
    existing = db.scalar(
        select(RfqActivityLog).where(
            RfqActivityLog.rfq_id == rfq_id,
            RfqActivityLog.message_vi == message_vi,
        )
    )
    if existing is None:
        db.add(
            RfqActivityLog(
                id=uuid.uuid4(),
                rfq_id=rfq_id,
                workshop_id=workshop_id,
                actor_user_id=actor_user_id,
                message_vi=message_vi,
                message_en=message_en,
                media_asset_id=media_asset_id,
            )
        )


def _seed_rfqs(
    db: Session,
    settings: Settings,
    media_cache: dict[tuple[str, str], MediaAsset],
    *,
    admin: User,
    buyer_main: User,
    buyer_corp: User,
    workshops_by_slug: dict[str, Workshop],
    categories: dict[str, Category],
    products_by_slug: dict[str, Product],
    today: date,
) -> None:
    an_gom = workshops_by_slug["xuong-an-gom"]
    gom_moc = workshops_by_slug["gom-moc"]
    nha_gom_lam = workshops_by_slug["nha-gom-lam"]
    thanh_ngoc = workshops_by_slug["gom-thanh-ngoc"]
    gift_cat = categories["coc-qua-tang"]
    tea_cat = categories["am-chen"]
    mug_product = products_by_slug["coc-qua-tang-doanh-nghiep-men-lam"]

    # 1. RFQ-026 — Iconic bidding request (5,000 cobalt mugs, 3 bids summing to 238,000,000 VND)
    rfq026 = db.scalar(select(Rfq).where(Rfq.rfq_code == "RFQ-026"))
    if rfq026 is None:
        rfq026 = Rfq(
            id=uuid.uuid4(),
            rfq_code="RFQ-026",
            buyer_user_id=buyer_main.id,
            category_id=gift_cat.id,
            source_product_id=mug_product.id,
            title_vi="Báo giá cho đơn cốc men lam",
            title_en="Quotation for Cobalt-Glaze Gift Mugs",
            description_vi=(
                "Đặt sản xuất 5.000 cốc sứ men lam quà tặng sự kiện cuối năm, có in logo hoa sen "
                "theo mẫu đính kèm và giao hàng tận nơi tại Thành phố Hà Nội."
            ),
            description_en=(
                "Custom order of 5,000 cobalt-glazed gift mugs for our year-end event featuring "
                "the attached lotus logo emblem, delivered within Hanoi."
            ),
            quantity=5000,
            glaze_requirement="Men lam truyền thống",
            custom_logo_required=True,
            deadline=date(2027, 2, 15),
            status=RfqStatus.BIDDING.value,
        )
        db.add(rfq026)
        db.flush()
    _ensure_rfq_logo(settings, rfq026)

    for ws, price, max_qty, days, note_vi, note_en in (
        (
            an_gom,
            48_000,
            2000,
            25,
            "Sẵn sàng nung hai mẻ men lam đồng đều theo mẫu logo đính kèm.",
            "Ready to fire two uniform cobalt batches matching the attached logo.",
        ),
        (
            gom_moc,
            46_000,
            2000,
            28,
            "Tối ưu chi phí đóng hộp carton tiêu chuẩn quà tặng doanh nghiệp.",
            "Cost-effective standard corporate gift boxing included.",
        ),
        (
            nha_gom_lam,
            50_000,
            1000,
            24,
            "Hỗ trợ đẩy nhanh tiến độ nung và in decal nhiệt cao cấp.",
            "Expedited firing schedule with durable high-temp logo decals.",
        ),
    ):
        _ensure_rfq_target(db, rfq_id=rfq026.id, workshop_id=ws.id)
        _ensure_rfq_bid(
            db,
            rfq_id=rfq026.id,
            workshop_id=ws.id,
            unit_price_vnd=price,
            max_quantity=max_qty,
            lead_time_days=days,
            notes_vi=note_vi,
            notes_en=note_en,
            status="active",
        )

    # 2. RFQ-027 — In-production multi-workshop order (1200/2000, 800/2000, 600/1000)
    rfq027 = db.scalar(select(Rfq).where(Rfq.rfq_code == "RFQ-027"))
    if rfq027 is None:
        rfq027 = Rfq(
            id=uuid.uuid4(),
            rfq_code="RFQ-027",
            buyer_user_id=buyer_corp.id,
            category_id=gift_cat.id,
            title_vi="Cốc quà tặng sự kiện di sản 2027",
            title_en="Heritage Summit 2027 Gift Mugs",
            description_vi=(
                "Đơn đặt hàng phối hợp 3 xưởng tại Xã Bát Tràng, Thành phố Hà Nội với tổng số "
                "lượng 5.000 cốc sứ tráng men đồng bộ."
            ),
            description_en=(
                "Coordinated multi-workshop order of 5,000 glazed mugs produced across three "
                "verified studios in Bát Tràng Commune, Hanoi."
            ),
            quantity=5000,
            glaze_requirement="Men lam & gốm mộc",
            custom_logo_required=False,
            deadline=date(2027, 1, 30),
            status=RfqStatus.IN_PRODUCTION.value,
        )
        db.add(rfq027)
        db.flush()

    alloc_specs = (
        (
            an_gom,
            "BT-RFQ-027A",
            "Lô điều phối RFQ-027 — Xưởng An Gốm",
            "RFQ-027 Allocation — An Gom Studio",
            2000,
            1200,
            48_000,
            25,
            "firing",
            BatchStatus.FIRING,
            "milestone_kiln_firing.webp",
            "Xưởng An Gốm đã hoàn tất 1.200/2.000 cốc và đang nung mẻ tiếp theo.",
            "An Gom Studio completed 1,200/2,000 mugs and is firing the next kiln load.",
        ),
        (
            gom_moc,
            "BT-RFQ-027B",
            "Lô điều phối RFQ-027 — Gốm Mộc",
            "RFQ-027 Allocation — Gom Moc",
            2000,
            800,
            46_000,
            28,
            "glazing",
            BatchStatus.GLAZING,
            "milestone_cobalt_glazing.webp",
            "Gốm Mộc đã tráng men đạt 800/2.000 cốc theo đúng sắc độ mẫu.",
            "Gom Moc glazed 800/2,000 mugs matching the approved glaze sample.",
        ),
        (
            nha_gom_lam,
            "BT-RFQ-027C",
            "Lô điều phối RFQ-027 — Nhà Gốm Lam",
            "RFQ-027 Allocation — Nha Gom Lam",
            1000,
            600,
            50_000,
            24,
            "firing",
            BatchStatus.FIRING,
            "milestone_wheel_shaping.webp",
            "Nhà Gốm Lam đã hoàn thiện 600/1.000 cốc và chuẩn bị đóng gói đợt 1.",
            "Nha Gom Lam finished 600/1,000 mugs and is preparing batch 1 packaging.",
        ),
    )
    for (
        ws,
        bcode,
        btitle_vi,
        btitle_en,
        alloc_qty,
        done_qty,
        price,
        days,
        stage,
        bstatus,
        asset_name,
        log_vi,
        log_en,
    ) in alloc_specs:
        _ensure_rfq_target(db, rfq_id=rfq027.id, workshop_id=ws.id)
        bid = _ensure_rfq_bid(
            db,
            rfq_id=rfq027.id,
            workshop_id=ws.id,
            unit_price_vnd=price,
            max_quantity=alloc_qty,
            lead_time_days=days,
            notes_vi="Cam kết giao đúng tiến độ phân bổ.",
            notes_en="Committed to delivering on the allocated schedule.",
            status="accepted",
        )
        batch = _ensure_batch(
            db,
            settings,
            media_cache,
            spec=_BatchSpec(
                batch_code=bcode,
                workshop_slug=ws.slug,
                batch_type=BatchType.RFQ_ORDER,
                title_vi=btitle_vi,
                title_en=btitle_en,
                quantity=alloc_qty,
                completed_quantity=done_qty,
                status=bstatus,
                completed_at=None,
                hero_asset=asset_name,
                product_slugs=(),
                milestones=(
                    _MilestoneSpec(
                        1,
                        date(2026, 12, 16),
                        "Cập nhật tiến độ sản xuất",
                        "Production progress milestone",
                        log_vi,
                        log_en,
                        asset_name,
                    ),
                ),
            ),
            workshop=ws,
            products_by_slug=products_by_slug,
        )
        existing_alloc = db.scalar(
            select(RfqAllocation).where(
                RfqAllocation.rfq_id == rfq027.id,
                RfqAllocation.workshop_id == ws.id,
            )
        )
        if existing_alloc is None:
            db.add(
                RfqAllocation(
                    id=uuid.uuid4(),
                    rfq_id=rfq027.id,
                    bid_id=bid.id,
                    workshop_id=ws.id,
                    allocated_quantity=alloc_qty,
                    locked_unit_price_vnd=price,
                    promised_lead_time_days=days,
                    completed_quantity=done_qty,
                    stage=stage,
                    production_batch_id=batch.id,
                )
            )
        log_asset = _get_or_create_media_asset(
            db,
            settings,
            media_cache,
            filename=asset_name,
            category=MediaCategory.MILESTONE,
            owner_user_id=ws.owner_user_id,
        )
        _ensure_rfq_log(
            db,
            rfq_id=rfq027.id,
            workshop_id=ws.id,
            actor_user_id=ws.owner_user_id,
            message_vi=log_vi,
            message_en=log_en,
            media_asset_id=log_asset.id,
        )
    _ensure_rfq_log(
        db,
        rfq_id=rfq027.id,
        workshop_id=None,
        actor_user_id=admin.id,
        message_vi="Ban Quản lý đã phê duyệt điều phối 3 xưởng cho đơn RFQ-027.",
        message_en="Management Board confirmed the 3-workshop allocation for RFQ-027.",
    )

    # 3. RFQ-028 — Draft request saved by Buyer
    rfq028 = db.scalar(select(Rfq).where(Rfq.rfq_code == "RFQ-028"))
    if rfq028 is None:
        db.add(
            Rfq(
                id=uuid.uuid4(),
                rfq_code="RFQ-028",
                buyer_user_id=buyer_main.id,
                category_id=tea_cat.id,
                title_vi="Bản nháp bộ ấm chén men ngọc quà Tết",
                title_en="Draft Celadon Tea Sets for Lunar New Year",
                description_vi=(
                    "Dự kiến đặt 150 bộ ấm chén men ngọc kèm hộp quà lụa, đang hoàn thiện "
                    "thiết kế thiệp."
                ),
                description_en=(
                    "Planning 150 celadon tea sets in silk-lined gift boxes; greeting card "
                    "artwork pending."
                ),
                quantity=150,
                glaze_requirement="Men ngọc",
                custom_logo_required=False,
                deadline=date(2027, 3, 10),
                draft_workshop_ids=[str(thanh_ngoc.id)],
                status=RfqStatus.DRAFT.value,
            )
        )

    # 4. RFQ-025 — Delivered historical order
    rfq025 = db.scalar(select(Rfq).where(Rfq.rfq_code == "RFQ-025"))
    if rfq025 is None:
        rfq025 = Rfq(
            id=uuid.uuid4(),
            rfq_code="RFQ-025",
            buyer_user_id=buyer_corp.id,
            category_id=tea_cat.id,
            title_vi="Bộ trà men lam hội nghị mùa thu 2026",
            title_en="Autumn 2026 Conference Cobalt Tea Sets",
            description_vi=(
                "Đơn hàng 100 bộ ấm chén sen lam đã bàn giao đầy đủ và nghiệm thu tại Thành "
                "phố Hà Nội."
            ),
            description_en=("Order of 100 cobalt lotus tea sets completed and accepted in Hanoi."),
            quantity=100,
            glaze_requirement="Men lam",
            custom_logo_required=False,
            deadline=date(2026, 10, 20),
            status=RfqStatus.DELIVERED.value,
        )
        db.add(rfq025)
        db.flush()

    _ensure_rfq_target(db, rfq_id=rfq025.id, workshop_id=an_gom.id)
    bid_025 = _ensure_rfq_bid(
        db,
        rfq_id=rfq025.id,
        workshop_id=an_gom.id,
        unit_price_vnd=640_000,
        max_quantity=100,
        lead_time_days=20,
        notes_vi="Bao gồm đóng hộp lót xốp an toàn vận chuyển.",
        notes_en="Includes protective foam-lined gift boxes.",
        status="accepted",
    )
    if (
        db.scalar(
            select(RfqAllocation).where(
                RfqAllocation.rfq_id == rfq025.id,
                RfqAllocation.workshop_id == an_gom.id,
            )
        )
        is None
    ):
        db.add(
            RfqAllocation(
                id=uuid.uuid4(),
                rfq_id=rfq025.id,
                bid_id=bid_025.id,
                workshop_id=an_gom.id,
                allocated_quantity=100,
                locked_unit_price_vnd=640_000,
                promised_lead_time_days=20,
                completed_quantity=100,
                stage="delivered",
                production_batch_id=None,
            )
        )
    _ensure_rfq_log(
        db,
        rfq_id=rfq025.id,
        workshop_id=an_gom.id,
        actor_user_id=an_gom.owner_user_id,
        message_vi="Đã giao đủ 100/100 bộ trà men lam và hoàn tất nghiệm thu.",
        message_en="Delivered 100/100 cobalt tea sets and completed final acceptance.",
    )

    # 5. RFQ-029 — Secondary bidding RFQ demonstrating overdue lead-time warning badge
    hoang_giang = workshops_by_slug["lo-gom-hoang-giang"]
    vase_cat = categories["binh-hoa"]
    celadon_vase = products_by_slug["binh-hoa-men-ngoc-cham-sen"]
    rfq029 = db.scalar(select(Rfq).where(Rfq.rfq_code == "RFQ-029"))
    if rfq029 is None:
        rfq029 = Rfq(
            id=uuid.uuid4(),
            rfq_code="RFQ-029",
            buyer_user_id=buyer_main.id,
            category_id=vase_cat.id,
            source_product_id=celadon_vase.id,
            title_vi="Bình hoa men ngọc trưng bày triển lãm quý 1",
            title_en="Celadon Display Vases for Q1 Exhibition",
            description_vi=(
                "Cần 300 bình hoa men ngọc chạm sen phục vụ không gian trưng bày văn hoá tại "
                "Thành phố Hà Nội, ưu tiên xưởng đảm bảo tiến độ bàn giao."
            ),
            description_en=(
                "Requesting 300 hand-carved celadon lotus vases for a cultural exhibition in "
                "Hanoi, prioritizing studios that meet the delivery deadline."
            ),
            quantity=300,
            glaze_requirement="Men ngọc",
            custom_logo_required=False,
            deadline=today + timedelta(days=14),
            status=RfqStatus.BIDDING.value,
        )
        db.add(rfq029)
        db.flush()

    _ensure_rfq_target(db, rfq_id=rfq029.id, workshop_id=thanh_ngoc.id)
    _ensure_rfq_target(db, rfq_id=rfq029.id, workshop_id=hoang_giang.id)
    _ensure_rfq_target(db, rfq_id=rfq029.id, workshop_id=an_gom.id)
    _ensure_rfq_bid(
        db,
        rfq_id=rfq029.id,
        workshop_id=thanh_ngoc.id,
        unit_price_vnd=920_000,
        max_quantity=200,
        lead_time_days=10,
        notes_vi="Sẵn phôi đất, cam kết bàn giao đúng hạn trước ngày khai mạc.",
        notes_en="Bisque stock ready; guaranteed on-time delivery before opening day.",
        status="active",
    )
    _ensure_rfq_bid(
        db,
        rfq_id=rfq029.id,
        workshop_id=hoang_giang.id,
        unit_price_vnd=860_000,
        max_quantity=200,
        lead_time_days=22,
        notes_vi="Giá ưu đãi nhưng cần thêm thời gian chờ mẻ lò gạch kế tiếp.",
        notes_en="Discounted price but requires extra time for the next brick-kiln firing.",
        status="active",
    )


def _seed_retail_orders(
    db: Session,
    *,
    buyer_main: User,
    workshops_by_slug: dict[str, Workshop],
    products_by_slug: dict[str, Product],
) -> None:
    an_gom = workshops_by_slug["xuong-an-gom"]
    bt026 = db.scalar(select(ProductionBatch).where(ProductionBatch.batch_code == "BT-026"))
    mug_pair = products_by_slug["bo-coc-men-lam-an-gom"]
    tea_set = products_by_slug["am-chen-sen-men-lam-an-gom"]
    tableware = products_by_slug["bo-bat-dia-cuc-lam-an-gom"]

    order_specs: tuple[_RetailOrderSpec, ...] = (
        _RetailOrderSpec(
            order_code="DH-2026-VQ01",
            payment_method=RetailPaymentMethod.BANK_TRANSFER.value,
            status=RetailOrderStatus.PENDING.value,
            payment_status=RetailPaymentStatus.UNPAID.value,
            payment_reference=None,
            paid_at=None,
            shipping_fee_vnd=30_000,
            expected_total_vnd=510_000,
            buyer_note="Giao giờ hành chính, gọi trước khi đến.",
            lines=(_OrderLineSpec(product=mug_pair, quantity=2),),
        ),
        _RetailOrderSpec(
            order_code="DH-2026-QR02",
            payment_method=RetailPaymentMethod.BANK_TRANSFER.value,
            status=RetailOrderStatus.DELIVERED.value,
            payment_status=RetailPaymentStatus.PAID.value,
            payment_reference="VCB202612150002",
            paid_at=datetime(2026, 12, 15, 9, 30, tzinfo=UTC),
            shipping_fee_vnd=0,
            expected_total_vnd=1_360_000,
            buyer_note="Đóng gói quà biếu kèm tem QR truy xuất lô.",
            lines=(
                _OrderLineSpec(
                    product=tea_set,
                    quantity=2,
                    batch_id=bt026.id if bt026 is not None else None,
                ),
            ),
        ),
        _RetailOrderSpec(
            order_code="DH-2026-CD03",
            payment_method=RetailPaymentMethod.COD.value,
            status=RetailOrderStatus.PENDING.value,
            payment_status=RetailPaymentStatus.UNPAID.value,
            payment_reference=None,
            paid_at=None,
            shipping_fee_vnd=30_000,
            expected_total_vnd=950_000,
            buyer_note="Kiểm tra men sứ trước khi thanh toán tiền mặt.",
            lines=(_OrderLineSpec(product=tableware, quantity=1),),
        ),
    )

    for spec in order_specs:
        existing = db.scalar(select(RetailOrder).where(RetailOrder.order_code == spec.order_code))
        if existing is not None:
            continue
        subtotal_vnd = sum(line.product.price_vnd * line.quantity for line in spec.lines)
        total_vnd = subtotal_vnd + spec.shipping_fee_vnd
        if total_vnd != spec.expected_total_vnd:
            raise ValueError(
                f"Seed order {spec.order_code} total mismatch: "
                f"{total_vnd} != {spec.expected_total_vnd}"
            )
        order = RetailOrder(
            id=uuid.uuid4(),
            order_code=spec.order_code,
            buyer_user_id=buyer_main.id,
            workshop_id=an_gom.id,
            recipient_name=buyer_main.full_name,
            recipient_phone="0904123456",
            shipping_address="Số 45 Phố Huế, Phường Hai Bà Trưng, Thành phố Hà Nội",
            buyer_note=spec.buyer_note,
            payment_method=spec.payment_method,
            payment_status=spec.payment_status,
            payment_reference=spec.payment_reference,
            status=spec.status,
            subtotal_vnd=subtotal_vnd,
            shipping_fee_vnd=spec.shipping_fee_vnd,
            total_vnd=total_vnd,
            paid_at=spec.paid_at,
        )
        db.add(order)
        db.flush()
        for line in spec.lines:
            db.add(
                RetailOrderItem(
                    id=uuid.uuid4(),
                    order_id=order.id,
                    product_id=line.product.id,
                    batch_id=line.batch_id,
                    product_name_snapshot_vi=line.product.name_vi,
                    product_name_snapshot_en=line.product.name_en,
                    unit_price_vnd=line.product.price_vnd,
                    quantity=line.quantity,
                    line_total_vnd=line.product.price_vnd * line.quantity,
                )
            )
    db.flush()


def _seed_visit_bookings(
    db: Session,
    *,
    buyer_main: User,
    buyer_corp: User,
    workshops_by_slug: dict[str, Workshop],
    today: date,
) -> None:
    booking_specs: tuple[_VisitBookingSpec, ...] = (
        _VisitBookingSpec(
            booking_code="TV-2026-AG01",
            workshop=workshops_by_slug["xuong-an-gom"],
            buyer_user=buyer_main,
            visitor_phone="0904123456",
            visit_date=today + timedelta(days=3),
            time_slot="morning",
            guest_count=4,
            notes="Nhóm bạn muốn trải nghiệm vuốt bàn xoay và vẽ men lam cơ bản.",
            status="pending",
        ),
        _VisitBookingSpec(
            booking_code="TV-2026-AG02",
            workshop=workshops_by_slug["xuong-an-gom"],
            buyer_user=buyer_main,
            visitor_phone="0904123456",
            visit_date=today + timedelta(days=5),
            time_slot="afternoon",
            guest_count=6,
            notes="Đoàn khách gia đình tham quan lò nung tại Xã Bát Tràng, Thành phố Hà Nội.",
            status="confirmed",
            artisan_note=(
                "Xưởng đã giữ 6 bàn xoay ca chiều lúc 14:00, vui lòng xuất trình mã QR tại quầy."
            ),
        ),
        _VisitBookingSpec(
            booking_code="TV-2026-GM03",
            workshop=workshops_by_slug["gom-moc"],
            buyer_user=buyer_corp,
            visitor_phone="0909888776",
            visit_date=today - timedelta(days=7),
            time_slot="morning",
            guest_count=8,
            notes="Khảo sát không gian gốm mộc cho chương trình giao lưu văn hoá công ty.",
            status="completed",
            artisan_note="Đã hoàn tất buổi tham quan và gửi mẫu cốc gốm mộc cho đoàn.",
        ),
    )

    for spec in booking_specs:
        existing = db.scalar(
            select(VisitBooking).where(VisitBooking.booking_code == spec.booking_code)
        )
        if existing is not None:
            continue
        db.add(
            VisitBooking(
                id=uuid.uuid4(),
                booking_code=spec.booking_code,
                workshop_id=spec.workshop.id,
                buyer_user_id=spec.buyer_user.id,
                visitor_name=spec.buyer_user.full_name,
                visitor_phone=spec.visitor_phone,
                visitor_email=spec.buyer_user.email,
                visit_date=spec.visit_date,
                time_slot=spec.time_slot,
                guest_count=spec.guest_count,
                notes=spec.notes,
                status=spec.status,
                artisan_note=spec.artisan_note,
            )
        )
    db.flush()


def seed_demo_data(db: Session, settings: Settings) -> SeedSummary:
    """Populate the database idempotently with bilingual Bát Tràng exhibition & RFQ data."""
    hasher = Argon2PasswordHasher()
    admin_hash = hasher.hash(ADMIN_PASSWORD)
    buyer_hash = hasher.hash(BUYER_PASSWORD)
    artisan_hash = hasher.hash(ARTISAN_PASSWORD)

    media_cache: dict[tuple[str, str], MediaAsset] = {}
    today = datetime.now(VIETNAM_TZ).date()

    # 1. Core Admin & Buyer accounts
    admin = _get_or_create_user(
        db,
        email="admin@vcraft.vn",
        full_name="Ban Quản lý Làng gốm",
        password_hash=admin_hash,
        role=UserRole.ADMIN,
        is_active=True,
    )
    buyer_main = _get_or_create_user(
        db,
        email="buyer@vcraft.vn",
        full_name="Nguyễn Mai Anh",
        password_hash=buyer_hash,
        role=UserRole.BUYER,
        is_active=True,
    )
    buyer_corp = _get_or_create_user(
        db,
        email="corp.buyer@vcraft.vn",
        full_name="Trần Quốc Bảo",
        password_hash=buyer_hash,
        role=UserRole.BUYER,
        is_active=True,
    )

    # 2. Categories
    categories = _ensure_categories(db)

    # 3. Verified Workshops & Artisan owners
    workshops_by_slug: dict[str, Workshop] = {}
    for spec in _WORKSHOPS:
        owner = _get_or_create_user(
            db,
            email=spec.email,
            full_name=spec.full_name,
            password_hash=artisan_hash,
            role=UserRole.ARTISAN,
            is_active=True,
        )
        cover_asset = _get_or_create_media_asset(
            db,
            settings,
            media_cache,
            filename=spec.cover_asset,
            category=MediaCategory.WORKSHOP,
            owner_user_id=owner.id,
        )
        ws = db.scalar(select(Workshop).where(Workshop.slug == spec.slug))
        if ws is None:
            ws = Workshop(
                id=uuid.uuid4(),
                owner_user_id=owner.id,
                slug=spec.slug,
                name_vi=spec.name_vi,
                name_en=spec.name_en,
                tagline_vi=spec.tagline_vi,
                tagline_en=spec.tagline_en,
                artisan_name=spec.full_name,
                phone=spec.phone,
                address_vi=spec.address_vi,
                address_en=spec.address_en,
                history_vi=spec.history_vi,
                history_en=spec.history_en,
                opening_hours=spec.opening_hours,
                is_open_now=spec.is_open_now,
                has_experience=spec.has_experience,
                experience_desc_vi=spec.experience_desc_vi,
                experience_desc_en=spec.experience_desc_en,
                latitude=Decimal(spec.latitude),
                longitude=Decimal(spec.longitude),
                cover_media_id=cover_asset.id,
                is_verified=True,
                is_active=True,
                bank_bin=spec.bank_bin,
                bank_account_number=spec.bank_account_number,
                bank_account_holder=spec.bank_account_holder,
            )
            db.add(ws)
            db.flush()
        elif ws.bank_bin is None and spec.bank_bin is not None:
            ws.bank_bin = spec.bank_bin
            ws.bank_account_number = spec.bank_account_number
            ws.bank_account_holder = spec.bank_account_holder
            db.flush()

        _ensure_workshop_media(
            db,
            workshop_id=ws.id,
            asset_id=cover_asset.id,
            kind=WorkshopMediaKind.GALLERY,
            sort_order=0,
        )
        for idx, gallery_file in enumerate(spec.gallery_assets, start=1):
            gal_asset = _get_or_create_media_asset(
                db,
                settings,
                media_cache,
                filename=gallery_file,
                category=MediaCategory.WORKSHOP,
                owner_user_id=owner.id,
            )
            _ensure_workshop_media(
                db,
                workshop_id=ws.id,
                asset_id=gal_asset.id,
                kind=WorkshopMediaKind.GALLERY,
                sort_order=idx,
            )
        cert_asset = _get_or_create_media_asset(
            db,
            settings,
            media_cache,
            filename="certificate_artisan.webp",
            category=MediaCategory.CERTIFICATE,
            owner_user_id=owner.id,
        )
        _ensure_workshop_media(
            db,
            workshop_id=ws.id,
            asset_id=cert_asset.id,
            kind=WorkshopMediaKind.CERTIFICATE,
            sort_order=0,
        )
        workshops_by_slug[spec.slug] = ws

    # 4. Pending Workshop Applications (4 items matching Admin dashboard overview)
    for app_spec in _PENDING_APPLICATIONS:
        applicant = _get_or_create_user(
            db,
            email=app_spec.email,
            full_name=app_spec.full_name,
            password_hash=artisan_hash,
            role=UserRole.ARTISAN,
            is_active=False,
        )
        existing_app = db.scalar(
            select(WorkshopApplication).where(WorkshopApplication.application_code == app_spec.code)
        )
        if existing_app is None:
            app_photo = _get_or_create_media_asset(
                db,
                settings,
                media_cache,
                filename=app_spec.cover_asset,
                category=MediaCategory.WORKSHOP,
                owner_user_id=applicant.id,
            )
            app_cert = _get_or_create_media_asset(
                db,
                settings,
                media_cache,
                filename="certificate_artisan.webp",
                category=MediaCategory.CERTIFICATE,
                owner_user_id=applicant.id,
            )
            db.add(
                WorkshopApplication(
                    id=uuid.uuid4(),
                    application_code=app_spec.code,
                    user_id=applicant.id,
                    proposed_slug=app_spec.proposed_slug,
                    name_vi=app_spec.name_vi,
                    name_en=app_spec.name_en,
                    tagline_vi=app_spec.tagline_vi,
                    tagline_en=app_spec.tagline_en,
                    artisan_name=app_spec.full_name,
                    phone=app_spec.phone,
                    address_vi=app_spec.address_vi,
                    address_en=app_spec.address_en,
                    history_vi=app_spec.history_vi,
                    history_en=app_spec.history_en,
                    opening_hours=app_spec.opening_hours,
                    is_open_now=True,
                    has_experience=app_spec.has_experience,
                    latitude=Decimal(app_spec.latitude),
                    longitude=Decimal(app_spec.longitude),
                    workshop_media_ids=[str(app_photo.id)],
                    certificate_media_ids=[str(app_cert.id)],
                    status=WorkshopApplicationStatus.PENDING.value,
                )
            )

    # 5. Products (24 bilingual ceramic artworks)
    seed_slugs = tuple(p_spec.slug for p_spec in _PRODUCTS)
    existing_seed_products = db.scalars(select(Product).where(Product.slug.in_(seed_slugs))).all()
    backfill_stock_defaults = bool(existing_seed_products) and all(
        p.sale_enabled is True and p.stock_quantity == 20 for p in existing_seed_products
    )
    products_by_slug: dict[str, Product] = {}
    for p_spec in _PRODUCTS:
        ws = workshops_by_slug[p_spec.workshop_slug]
        cat = categories[p_spec.category_slug]
        p_asset = _get_or_create_media_asset(
            db,
            settings,
            media_cache,
            filename=p_spec.asset_name,
            category=MediaCategory.PRODUCT,
            owner_user_id=ws.owner_user_id,
        )
        product = db.scalar(select(Product).where(Product.slug == p_spec.slug))
        if product is None:
            product = Product(
                id=uuid.uuid4(),
                workshop_id=ws.id,
                category_id=cat.id,
                slug=p_spec.slug,
                name_vi=p_spec.name_vi,
                name_en=p_spec.name_en,
                description_vi=p_spec.description_vi,
                description_en=p_spec.description_en,
                glaze_type=p_spec.glaze_type.value,
                price_vnd=p_spec.price_vnd,
                dimensions=p_spec.dimensions,
                cover_media_id=p_asset.id,
                is_published=True,
                is_featured=p_spec.is_featured,
                sale_enabled=p_spec.sale_enabled,
                stock_quantity=p_spec.stock_quantity,
            )
            db.add(product)
            db.flush()
        elif backfill_stock_defaults and (
            product.sale_enabled != p_spec.sale_enabled
            or product.stock_quantity != p_spec.stock_quantity
        ):
            product.sale_enabled = p_spec.sale_enabled
            product.stock_quantity = p_spec.stock_quantity
            db.flush()

        existing_pm = db.scalar(
            select(ProductMedia).where(
                ProductMedia.product_id == product.id,
                ProductMedia.media_asset_id == p_asset.id,
            )
        )
        if existing_pm is None:
            db.add(
                ProductMedia(
                    id=uuid.uuid4(),
                    product_id=product.id,
                    media_asset_id=p_asset.id,
                    sort_order=0,
                )
            )
        products_by_slug[p_spec.slug] = product

    # 6. Exhibition Production Batches (6 exhibition + 3 linked RFQ order batches = 9 total)
    for b_spec in _EXHIBITION_BATCHES:
        _ensure_batch(
            db,
            settings,
            media_cache,
            spec=b_spec,
            workshop=workshops_by_slug[b_spec.workshop_slug],
            products_by_slug=products_by_slug,
        )

    # 7. RFQs (bidding incl. overdue bid RFQ-029, in_production, draft, delivered)
    _seed_rfqs(
        db,
        settings,
        media_cache,
        admin=admin,
        buyer_main=buyer_main,
        buyer_corp=buyer_corp,
        workshops_by_slug=workshops_by_slug,
        categories=categories,
        products_by_slug=products_by_slug,
        today=today,
    )

    # 7b. Retail orders (VietQR pending, paid+delivered linked to BT-026, COD pending)
    _seed_retail_orders(
        db,
        buyer_main=buyer_main,
        workshops_by_slug=workshops_by_slug,
        products_by_slug=products_by_slug,
    )

    # 7c. Workshop visit bookings (pending, confirmed, completed)
    _seed_visit_bookings(
        db,
        buyer_main=buyer_main,
        buyer_corp=buyer_corp,
        workshops_by_slug=workshops_by_slug,
        today=today,
    )

    # 8. Community News Posts (4 public + 2 internal)
    for post_spec in _COMMUNITY_POSTS:
        existing_post = db.scalar(select(CommunityPost).where(CommunityPost.slug == post_spec.slug))
        if existing_post is None:
            cover_id: uuid.UUID | None = None
            if post_spec.cover_asset is not None:
                news_asset = _get_or_create_media_asset(
                    db,
                    settings,
                    media_cache,
                    filename=post_spec.cover_asset,
                    category=MediaCategory.NEWS,
                    owner_user_id=admin.id,
                )
                cover_id = news_asset.id
            db.add(
                CommunityPost(
                    id=uuid.uuid4(),
                    slug=post_spec.slug,
                    category=post_spec.category.value,
                    visibility=post_spec.visibility.value,
                    is_pinned=post_spec.is_pinned,
                    title_vi=post_spec.title_vi,
                    title_en=post_spec.title_en,
                    summary_vi=post_spec.summary_vi,
                    summary_en=post_spec.summary_en,
                    content_vi=post_spec.content_vi,
                    content_en=post_spec.content_en,
                    cover_media_id=cover_id,
                    author_user_id=admin.id,
                    published_at=post_spec.published_at,
                )
            )

    db.commit()

    return SeedSummary(
        users=int(db.scalar(select(func.count()).select_from(User)) or 0),
        workshops=int(db.scalar(select(func.count()).select_from(Workshop)) or 0),
        pending_applications=int(
            db.scalar(
                select(func.count())
                .select_from(WorkshopApplication)
                .where(WorkshopApplication.status == WorkshopApplicationStatus.PENDING.value)
            )
            or 0
        ),
        products=int(db.scalar(select(func.count()).select_from(Product)) or 0),
        batches=int(db.scalar(select(func.count()).select_from(ProductionBatch)) or 0),
        rfqs=int(db.scalar(select(func.count()).select_from(Rfq)) or 0),
        retail_orders=int(db.scalar(select(func.count()).select_from(RetailOrder)) or 0),
        visit_bookings=int(db.scalar(select(func.count()).select_from(VisitBooking)) or 0),
        community_posts=int(db.scalar(select(func.count()).select_from(CommunityPost)) or 0),
        media_assets=int(db.scalar(select(func.count()).select_from(MediaAsset)) or 0),
    )


def main() -> int:
    """CLI entrypoint: `.venv/bin/python -m app.seed`."""
    settings = Settings()
    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as db:
            summary = seed_demo_data(db, settings)
    finally:
        engine.dispose()

    print(
        "Seed completed:",
        f"users={summary.users}",
        f"workshops={summary.workshops}",
        f"pending_apps={summary.pending_applications}",
        f"products={summary.products}",
        f"batches={summary.batches}",
        f"rfqs={summary.rfqs}",
        f"retail_orders={summary.retail_orders}",
        f"visit_bookings={summary.visit_bookings}",
        f"posts={summary.community_posts}",
        f"media_assets={summary.media_assets}",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
