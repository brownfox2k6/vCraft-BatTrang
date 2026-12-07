"""Repository for verified Workshop and WorkshopMedia persistence."""

import uuid
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import ColumnElement, case, delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.auth import User
from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind


def _escape_like_term(raw: str) -> str:
    return raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class WorkshopRepository:
    """Database persistence layer for verified workshops and attached media."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def slug_exists(self, slug: str) -> bool:
        """Return True if any verified workshop already uses the given slug."""
        existing = self._session.scalar(select(Workshop.id).where(Workshop.slug == slug))
        return existing is not None

    def get_by_id_for_update(self, workshop_id: uuid.UUID) -> Workshop | None:
        """Fetch a Workshop row locked with FOR UPDATE for atomic status changes."""
        return self._session.scalar(
            select(Workshop).where(Workshop.id == workshop_id).with_for_update()
        )

    def get_by_owner_user_id(self, owner_user_id: uuid.UUID) -> Workshop | None:
        """Fetch the Workshop owned by a user with ordered media attachments."""
        return self._session.scalar(
            select(Workshop)
            .options(selectinload(Workshop.media_items))
            .where(Workshop.owner_user_id == owner_user_id)
        )

    def get_by_owner_user_id_for_update(self, owner_user_id: uuid.UUID) -> Workshop | None:
        """Fetch and row-lock a user's Workshop without outer joins."""
        return self._session.scalar(
            select(Workshop).where(Workshop.owner_user_id == owner_user_id).with_for_update()
        )

    def list_media_items(self, workshop_id: uuid.UUID) -> list[WorkshopMedia]:
        """Return ordered WorkshopMedia attachments for a workshop directly from the DB."""
        return list(
            self._session.scalars(
                select(WorkshopMedia)
                .where(WorkshopMedia.workshop_id == workshop_id)
                .order_by(WorkshopMedia.sort_order.asc(), WorkshopMedia.created_at.asc())
            ).all()
        )

    def replace_media_items(
        self,
        *,
        workshop_id: uuid.UUID,
        media_asset_ids: Sequence[uuid.UUID],
        kind: WorkshopMediaKind,
    ) -> list[WorkshopMedia]:
        """Replace all WorkshopMedia rows of a given kind in exact display order."""
        self._session.execute(
            delete(WorkshopMedia).where(
                WorkshopMedia.workshop_id == workshop_id,
                WorkshopMedia.kind == kind.value,
            )
        )
        self._session.flush()
        return self.add_media_items(
            workshop_id=workshop_id,
            media_asset_ids=media_asset_ids,
            kind=kind,
            start_order=0,
        )

    def count_by_status(self) -> dict[str, int]:
        """Return workshop counts split into active, locked, and all totals."""
        row = self._session.execute(
            select(
                func.coalesce(func.sum(case((Workshop.is_active.is_(True), 1), else_=0)), 0),
                func.coalesce(func.sum(case((Workshop.is_active.is_(False), 1), else_=0)), 0),
                func.count(Workshop.id),
            )
        ).one()
        return {
            "active": int(row[0] or 0),
            "locked": int(row[1] or 0),
            "all": int(row[2] or 0),
        }

    def list_workshops_with_owners(
        self,
        *,
        q: str | None = None,
        is_active: bool | None = None,
    ) -> list[tuple[Workshop, User]]:
        """List workshops joined with owner accounts, filtered by query text and active flag."""
        stmt = select(Workshop, User).join(User, Workshop.owner_user_id == User.id)
        if is_active is not None:
            stmt = stmt.where(Workshop.is_active.is_(is_active))
        if q:
            pattern = f"%{_escape_like_term(q)}%"
            stmt = stmt.where(
                or_(
                    Workshop.name_vi.ilike(pattern, escape="\\"),
                    Workshop.name_en.ilike(pattern, escape="\\"),
                    Workshop.artisan_name.ilike(pattern, escape="\\"),
                    Workshop.slug.ilike(pattern, escape="\\"),
                    Workshop.phone.ilike(pattern, escape="\\"),
                    User.email.ilike(pattern, escape="\\"),
                )
            )
        stmt = stmt.order_by(Workshop.created_at.desc(), Workshop.id.desc())
        rows = self._session.execute(stmt).all()
        return [(row[0], row[1]) for row in rows]

    @staticmethod
    def public_filter() -> tuple[ColumnElement[bool], ...]:
        """Shared SQL predicates ensuring only verified, active workshops are publicly visible."""
        return (Workshop.is_verified.is_(True), Workshop.is_active.is_(True))

    def list_active_workshops(self) -> list[Workshop]:
        """Return verified, unlocked workshops eligible for public village visibility."""
        return list(
            self._session.scalars(
                select(Workshop)
                .where(*self.public_filter())
                .order_by(Workshop.created_at.desc(), Workshop.id.desc())
            ).all()
        )

    def list_public_workshops(
        self,
        *,
        q: str | None = None,
        open_now: bool | None = None,
        has_experience: bool | None = None,
        page: int = 1,
        page_size: int = 12,
    ) -> tuple[list[Workshop], int]:
        """Return a paginated list of publicly visible workshops and total matching count."""
        conditions: list[ColumnElement[bool]] = [*self.public_filter()]
        if open_now is not None:
            conditions.append(Workshop.is_open_now.is_(open_now))
        if has_experience is not None:
            conditions.append(Workshop.has_experience.is_(has_experience))
        cleaned_q = (q or "").strip()
        if cleaned_q:
            pattern = f"%{_escape_like_term(cleaned_q)}%"
            conditions.append(
                or_(
                    Workshop.name_vi.ilike(pattern, escape="\\"),
                    Workshop.name_en.ilike(pattern, escape="\\"),
                    Workshop.tagline_vi.ilike(pattern, escape="\\"),
                    Workshop.tagline_en.ilike(pattern, escape="\\"),
                    Workshop.artisan_name.ilike(pattern, escape="\\"),
                    Workshop.address_vi.ilike(pattern, escape="\\"),
                    Workshop.address_en.ilike(pattern, escape="\\"),
                )
            )

        total = int(self._session.scalar(select(func.count(Workshop.id)).where(*conditions)) or 0)
        offset = (max(1, page) - 1) * page_size
        rows = list(
            self._session.scalars(
                select(Workshop)
                .options(selectinload(Workshop.media_items))
                .where(*conditions)
                .order_by(Workshop.created_at.desc(), Workshop.id.desc())
                .offset(offset)
                .limit(page_size)
            ).all()
        )
        return rows, total

    def list_featured_public_workshops(self, *, limit: int = 3) -> list[Workshop]:
        """Return verified, active workshops prioritized by cover photo and recency."""
        safe_limit = max(1, min(limit, 12))
        return list(
            self._session.scalars(
                select(Workshop)
                .options(selectinload(Workshop.media_items))
                .where(*self.public_filter())
                .order_by(
                    Workshop.cover_media_id.is_not(None).desc(),
                    Workshop.is_open_now.desc(),
                    Workshop.created_at.desc(),
                    Workshop.id.desc(),
                )
                .limit(safe_limit)
            ).all()
        )

    def get_public_by_slug(self, slug: str) -> Workshop | None:
        """Fetch a verified, active workshop by slug with attached media items."""
        return self._session.scalar(
            select(Workshop)
            .options(selectinload(Workshop.media_items))
            .where(Workshop.slug == slug, *self.public_filter())
        )

    def get_by_application_ids(
        self,
        application_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, Workshop]:
        """Return a mapping of application_id -> Workshop for the given application IDs."""
        if not application_ids:
            return {}
        rows = self._session.scalars(
            select(Workshop).where(Workshop.application_id.in_(application_ids))
        ).all()
        return {row.application_id: row for row in rows if row.application_id is not None}

    def create_workshop(
        self,
        *,
        owner_user_id: uuid.UUID,
        application_id: uuid.UUID | None,
        slug: str,
        name_vi: str,
        name_en: str | None,
        tagline_vi: str | None,
        tagline_en: str | None,
        artisan_name: str,
        phone: str,
        address_vi: str,
        address_en: str | None,
        history_vi: str,
        history_en: str | None,
        opening_hours: str,
        is_open_now: bool,
        has_experience: bool,
        experience_desc_vi: str | None,
        experience_desc_en: str | None,
        latitude: Decimal | None,
        longitude: Decimal | None,
        cover_media_id: uuid.UUID | None,
        is_verified: bool = True,
        is_active: bool = True,
    ) -> Workshop:
        """Stage a new Workshop row inside the active database transaction."""
        workshop = Workshop(
            owner_user_id=owner_user_id,
            application_id=application_id,
            slug=slug,
            name_vi=name_vi,
            name_en=name_en,
            tagline_vi=tagline_vi,
            tagline_en=tagline_en,
            artisan_name=artisan_name,
            phone=phone,
            address_vi=address_vi,
            address_en=address_en,
            history_vi=history_vi,
            history_en=history_en,
            opening_hours=opening_hours,
            is_open_now=is_open_now,
            has_experience=has_experience,
            experience_desc_vi=experience_desc_vi,
            experience_desc_en=experience_desc_en,
            latitude=latitude,
            longitude=longitude,
            cover_media_id=cover_media_id,
            is_verified=is_verified,
            is_active=is_active,
        )
        self._session.add(workshop)
        self._session.flush()
        return workshop

    def add_media_items(
        self,
        *,
        workshop_id: uuid.UUID,
        media_asset_ids: Sequence[uuid.UUID],
        kind: WorkshopMediaKind,
        start_order: int = 0,
    ) -> list[WorkshopMedia]:
        """Stage WorkshopMedia attachment rows for a workshop in display order."""
        items: list[WorkshopMedia] = []
        for offset, media_asset_id in enumerate(media_asset_ids):
            item = WorkshopMedia(
                workshop_id=workshop_id,
                media_asset_id=media_asset_id,
                kind=kind.value,
                sort_order=start_order + offset,
            )
            self._session.add(item)
            items.append(item)
        if items:
            self._session.flush()
        return items

    def commit(self) -> None:
        """Commit the current database transaction."""
        self._session.commit()

    def rollback(self) -> None:
        """Roll back the current database transaction."""
        self._session.rollback()

    def list_public_map_workshops(
        self,
        *,
        q: str | None = None,
        open_now: bool | None = None,
        has_experience: bool | None = None,
    ) -> list[Workshop]:
        """Return verified, active workshops with valid coordinates for the village map."""
        conditions: list[ColumnElement[bool]] = [
            *self.public_filter(),
            Workshop.latitude.is_not(None),
            Workshop.longitude.is_not(None),
        ]
        if open_now is not None:
            conditions.append(Workshop.is_open_now.is_(open_now))
        if has_experience is not None:
            conditions.append(Workshop.has_experience.is_(has_experience))
        cleaned_q = (q or "").strip()
        if cleaned_q:
            pattern = f"%{_escape_like_term(cleaned_q)}%"
            conditions.append(
                or_(
                    Workshop.name_vi.ilike(pattern, escape="\\"),
                    Workshop.name_en.ilike(pattern, escape="\\"),
                    Workshop.tagline_vi.ilike(pattern, escape="\\"),
                    Workshop.tagline_en.ilike(pattern, escape="\\"),
                    Workshop.artisan_name.ilike(pattern, escape="\\"),
                    Workshop.address_vi.ilike(pattern, escape="\\"),
                    Workshop.address_en.ilike(pattern, escape="\\"),
                    Workshop.experience_desc_vi.ilike(pattern, escape="\\"),
                    Workshop.experience_desc_en.ilike(pattern, escape="\\"),
                )
            )
        return list(
            self._session.scalars(
                select(Workshop)
                .options(selectinload(Workshop.media_items))
                .where(*conditions)
                .order_by(
                    Workshop.is_open_now.desc(),
                    Workshop.name_vi.asc(),
                    Workshop.id.asc(),
                )
            ).all()
        )
