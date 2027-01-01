"""ORM domain models registry imported by Alembic for metadata discovery."""

from app.core.database import Base
from app.models.audit import AuditLog
from app.models.auth import LoginAttempt, User, UserRole, UserSession
from app.models.batch import (
    BatchMilestone,
    BatchProduct,
    BatchStatus,
    BatchType,
    ProductionBatch,
)
from app.models.community import CommunityPost, CommunityPostCategory, CommunityPostVisibility
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category, GlazeType, Product, ProductMedia
from app.models.retail_order import (
    RetailOrder,
    RetailOrderItem,
    RetailOrderStatus,
    RetailPaymentMethod,
    RetailPaymentStatus,
)
from app.models.rfq import Rfq, RfqActivityLog, RfqAllocation, RfqBid, RfqStatus, RfqTarget
from app.models.visit_booking import VisitBooking
from app.models.workshop import (
    Workshop,
    WorkshopApplication,
    WorkshopApplicationStatus,
    WorkshopMedia,
    WorkshopMediaKind,
)

__all__ = [
    "AuditLog",
    "Base",
    "BatchMilestone",
    "BatchProduct",
    "BatchStatus",
    "BatchType",
    "CommunityPost",
    "CommunityPostCategory",
    "CommunityPostVisibility",
    "Category",
    "GlazeType",
    "LoginAttempt",
    "MediaAsset",
    "MediaCategory",
    "Product",
    "ProductMedia",
    "ProductionBatch",
    "RetailOrder",
    "RetailOrderItem",
    "RetailOrderStatus",
    "RetailPaymentMethod",
    "RetailPaymentStatus",
    "Rfq",
    "RfqActivityLog",
    "RfqAllocation",
    "RfqBid",
    "RfqStatus",
    "RfqTarget",
    "User",
    "UserRole",
    "UserSession",
    "VisitBooking",
    "Workshop",
    "WorkshopApplication",
    "WorkshopApplicationStatus",
    "WorkshopMedia",
    "WorkshopMediaKind",
]
