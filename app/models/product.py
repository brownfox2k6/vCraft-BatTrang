"""ORM models for ceramic product categories, artisan products, and product media."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class GlazeType(StrEnum):
    """Canonical Bát Tràng ceramic glaze classifications."""

    MEN_LAM = "men_lam"
    MEN_RAN = "men_ran"
    MEN_NGOC = "men_ngoc"
    GOM_MOC = "gom_moc"
    MEN_NAU = "men_nau"
    MEN_KHAC = "men_khac"


DEFAULT_CATEGORIES: tuple[tuple[uuid.UUID, str, str, str, int], ...] = (
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.am-chen"),
        "am-chen",
        "Ấm chén",
        "Tea Sets",
        1,
    ),
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.binh-hoa"),
        "binh-hoa",
        "Bình hoa",
        "Vases",
        2,
    ),
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.do-tho"),
        "do-tho",
        "Đồ thờ",
        "Altar Ceramics",
        3,
    ),
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.coc-qua-tang"),
        "coc-qua-tang",
        "Cốc quà tặng",
        "Gift Mugs",
        4,
    ),
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.bat-dia"),
        "bat-dia",
        "Bát đĩa",
        "Tableware",
        5,
    ),
)


class Category(Base):
    """Bilingual ceramic product category shared across artisan forms and public catalog."""

    __tablename__ = "categories"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    name_vi: Mapped[str] = mapped_column(String(120), nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )


class Product(Base):
    """Ceramic artwork listed by a verified Bát Tràng artisan workshop."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "glaze_type IN ('men_lam', 'men_ran', 'men_ngoc', 'gom_moc', 'men_nau', 'men_khac')",
            name="ck_products_glaze_type",
        ),
        CheckConstraint("price_vnd > 0", name="ck_products_price_vnd_positive"),
        CheckConstraint("stock_quantity >= 0", name="ck_products_stock_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workshop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workshops.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(String(180), unique=True, index=True, nullable=False)
    name_vi: Mapped[str] = mapped_column(String(200), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description_vi: Mapped[str] = mapped_column(Text, nullable=False)
    description_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    glaze_type: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    price_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    dimensions: Mapped[str | None] = mapped_column(String(120), nullable=True)
    cover_media_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("media_assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_published: Mapped[bool] = mapped_column(
        Boolean, index=True, nullable=False, default=True, server_default=text("true")
    )
    is_featured: Mapped[bool] = mapped_column(
        Boolean, index=True, nullable=False, default=False, server_default=text("false")
    )
    sale_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    stock_quantity: Mapped[int] = mapped_column(
        Integer, nullable=False, default=20, server_default=text("20")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    media_items: Mapped[list["ProductMedia"]] = relationship(
        "ProductMedia",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="ProductMedia.sort_order, ProductMedia.created_at",
    )


class ProductMedia(Base):
    """Ordered WebP media asset attached to a ceramic product."""

    __tablename__ = "product_media"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("media_assets.id", ondelete="CASCADE"),
        nullable=False,
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    product: Mapped[Product] = relationship("Product", back_populates="media_items")
