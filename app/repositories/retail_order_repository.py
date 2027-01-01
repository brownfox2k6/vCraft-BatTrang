"""Repository for retail ceramic orders, order items, and row-locked inventory queries."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.auth import User
from app.models.product import Product
from app.models.retail_order import RetailOrder, RetailOrderItem
from app.models.workshop import Workshop


class RetailOrderRepository:
    """SQLAlchemy 2.x repository for retail orders with deterministic FOR UPDATE locking."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_products_by_ids(
        self,
        product_ids: Sequence[uuid.UUID],
    ) -> list[tuple[Product, Workshop, User]]:
        """Lock product rows in ascending UUID order to avoid deadlocks and overselling."""
        unique_sorted = sorted(set(product_ids))
        if not unique_sorted:
            return []
        stmt = (
            select(Product, Workshop, User)
            .join(Workshop, Product.workshop_id == Workshop.id)
            .join(User, Workshop.owner_user_id == User.id)
            .where(Product.id.in_(unique_sorted))
            .order_by(Product.id.asc())
            .with_for_update(of=Product)
        )
        rows = self._session.execute(stmt).all()
        return [(row[0], row[1], row[2]) for row in rows]

    def order_code_exists(self, order_code: str) -> bool:
        """Return True when an order already uses the supplied order code."""
        return (
            self._session.scalar(select(RetailOrder.id).where(RetailOrder.order_code == order_code))
            is not None
        )

    def payment_reference_exists(
        self,
        payment_reference: str,
        *,
        exclude_order_id: uuid.UUID | None = None,
    ) -> bool:
        """Return True when another order already recorded this payment reference."""
        stmt = select(RetailOrder.id).where(RetailOrder.payment_reference == payment_reference)
        if exclude_order_id is not None:
            stmt = stmt.where(RetailOrder.id != exclude_order_id)
        return self._session.scalar(stmt) is not None

    def get_by_code(self, order_code: str) -> RetailOrder | None:
        """Fetch a retail order with its items by public order_code."""
        return self._session.scalar(
            select(RetailOrder)
            .options(selectinload(RetailOrder.items))
            .where(RetailOrder.order_code == order_code)
        )

    def get_by_code_for_update(self, order_code: str) -> RetailOrder | None:
        """Fetch and row-lock a retail order with its items for atomic transitions."""
        order = self._session.scalar(
            select(RetailOrder).where(RetailOrder.order_code == order_code).with_for_update()
        )
        if order is None:
            return None
        _ = list(
            self._session.scalars(
                select(RetailOrderItem)
                .where(RetailOrderItem.order_id == order.id)
                .order_by(RetailOrderItem.id.asc())
            ).all()
        )
        self._session.refresh(order, attribute_names=["items"])
        return order

    def list_by_buyer_and_idempotency_key(
        self,
        buyer_user_id: uuid.UUID,
        idempotency_key: str,
    ) -> list[RetailOrder]:
        """Load orders previously created by a buyer for an idempotency key."""
        return list(
            self._session.scalars(
                select(RetailOrder)
                .options(selectinload(RetailOrder.items))
                .where(
                    RetailOrder.buyer_user_id == buyer_user_id,
                    RetailOrder.idempotency_key == idempotency_key,
                )
                .order_by(RetailOrder.created_at.asc(), RetailOrder.order_code.asc())
            ).all()
        )

    def list_by_buyer(self, buyer_user_id: uuid.UUID) -> list[RetailOrder]:
        """List all retail orders placed by a Buyer, newest first."""
        return list(
            self._session.scalars(
                select(RetailOrder)
                .options(selectinload(RetailOrder.items))
                .where(RetailOrder.buyer_user_id == buyer_user_id)
                .order_by(RetailOrder.created_at.desc(), RetailOrder.id.desc())
            ).all()
        )

    def list_by_workshop(
        self,
        workshop_id: uuid.UUID,
        *,
        status: str | None = None,
    ) -> list[RetailOrder]:
        """List retail orders belonging to a workshop with optional status filter."""
        stmt = (
            select(RetailOrder)
            .options(selectinload(RetailOrder.items))
            .where(RetailOrder.workshop_id == workshop_id)
        )
        if status:
            stmt = stmt.where(RetailOrder.status == status)
        return list(
            self._session.scalars(
                stmt.order_by(RetailOrder.created_at.desc(), RetailOrder.id.desc())
            ).all()
        )

    def list_all(self, *, status: str | None = None) -> list[RetailOrder]:
        """List all village-wide retail orders for the Management Board."""
        stmt = select(RetailOrder).options(selectinload(RetailOrder.items))
        if status:
            stmt = stmt.where(RetailOrder.status == status)
        return list(
            self._session.scalars(
                stmt.order_by(RetailOrder.created_at.desc(), RetailOrder.id.desc())
            ).all()
        )

    def get_item_for_order(
        self,
        order_id: uuid.UUID,
        item_id: uuid.UUID,
    ) -> RetailOrderItem | None:
        """Fetch a single line item strictly scoped to the given order."""
        return self._session.scalar(
            select(RetailOrderItem).where(
                RetailOrderItem.id == item_id,
                RetailOrderItem.order_id == order_id,
            )
        )

    def add_order(self, order: RetailOrder) -> RetailOrder:
        """Add and flush a new RetailOrder row along with its items."""
        self._session.add(order)
        self._session.flush()
        return order

    def load_workshops_by_ids(self, workshop_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Workshop]:
        """Load workshops mapped by UUID for serialization."""
        unique = list(dict.fromkeys(workshop_ids))
        if not unique:
            return {}
        rows = self._session.scalars(select(Workshop).where(Workshop.id.in_(unique))).all()
        return {row.id: row for row in rows}

    def load_users_by_ids(self, user_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, User]:
        """Load users mapped by UUID for admin/artisan serialization."""
        unique = list(dict.fromkeys(user_ids))
        if not unique:
            return {}
        rows = self._session.scalars(select(User).where(User.id.in_(unique))).all()
        return {row.id: row for row in rows}

    def commit(self) -> None:
        """Commit the current database transaction."""
        self._session.commit()

    def rollback(self) -> None:
        """Rollback the current database transaction."""
        self._session.rollback()
