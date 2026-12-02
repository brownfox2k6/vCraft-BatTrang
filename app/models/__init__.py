"""ORM domain models registry imported by Alembic for metadata discovery."""

from app.core.database import Base
from app.models.audit import AuditLog
from app.models.auth import LoginAttempt, User, UserRole, UserSession
from app.models.community import CommunityPost, CommunityPostCategory, CommunityPostVisibility
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category, GlazeType, Product, ProductMedia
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
    "User",
    "UserRole",
    "UserSession",
    "Workshop",
    "WorkshopApplication",
    "WorkshopApplicationStatus",
    "WorkshopMedia",
    "WorkshopMediaKind",
]
