"""Repository for verified Workshop and WorkshopMedia persistence."""

import uuid
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind


class WorkshopRepository:
    """Database persistence layer for verified workshops and attached media."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def slug_exists(self, slug: str) -> bool:
        """Return True if any verified workshop already uses the given slug."""
        existing = self._session.scalar(select(Workshop.id).where(Workshop.slug == slug))
        return existing is not None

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
