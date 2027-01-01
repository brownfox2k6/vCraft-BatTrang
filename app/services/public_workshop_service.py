"""Public read-only service for verified Bát Tràng workshops directory and API."""

import math
import uuid
from dataclasses import dataclass

from pydantic import BaseModel

from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.fallback import localized_field
from app.models.media import MediaAsset
from app.models.workshop import Workshop, WorkshopMediaKind
from app.repositories.media_repository import MediaRepository
from app.repositories.workshop_repository import WorkshopRepository


def _media_url(relative_path: str) -> str:
    return f"/media/{relative_path.lstrip('/')}"


class PublicMediaImage(BaseModel):
    """Public WebP responsive image URLs for a workshop photo or cover."""

    thumb_url: str
    medium_url: str
    large_url: str


class PublicMediaPhoto(PublicMediaImage):
    """Public WebP photo including intrinsic dimensions for responsive <img> rendering."""

    width: int
    height: int


class PublicWorkshopSummary(BaseModel):
    """Public summary payload returned by GET /api/workshops and rendered on /xuong."""

    slug: str
    name: str
    tagline: str | None
    artisan_name: str
    address: str
    opening_hours: str
    is_open_now: bool
    has_experience: bool
    supports_vietqr: bool = False
    latitude: float | None
    longitude: float | None
    cover_image: PublicMediaImage | None


class PublicWorkshopDetail(PublicWorkshopSummary):
    """Full public profile model rendered on /xuong/{slug} without sensitive owner data."""

    phone: str
    history: str
    experience_desc: str | None
    cover_image: PublicMediaPhoto | None
    gallery_photos: list[PublicMediaPhoto]
    certificate_photos: list[PublicMediaPhoto]


MAP_DEFAULT_CENTER: tuple[float, float] = (20.9772, 105.9145)
MAP_DEFAULT_ZOOM: int = 16


class MapWorkshopItem(BaseModel):
    """Public map pin payload for a verified workshop with valid coordinates."""

    id: str
    slug: str
    name: str
    artisan_name: str
    opening_hours: str
    is_open_now: bool
    has_experience: bool
    experience_desc: str | None
    latitude: float
    longitude: float
    thumb_url: str | None
    medium_url: str | None
    profile_url: str


class MapDataPayload(BaseModel):
    """Map metadata and verified workshop pins returned by GET /api/workshops/map."""

    center: list[float]
    zoom: int
    workshops: list[MapWorkshopItem]


@dataclass(frozen=True)
class PublicWorkshopPage:
    """Paginated collection of publicly visible workshops."""

    items: list[PublicWorkshopSummary]
    page: int
    page_size: int
    total: int
    total_pages: int


def to_public_media_image(asset: MediaAsset) -> PublicMediaImage:
    """Convert a MediaAsset into public responsive WebP image URLs."""
    return PublicMediaImage(
        thumb_url=_media_url(asset.thumb_path),
        medium_url=_media_url(asset.medium_path),
        large_url=_media_url(asset.large_path),
    )


def to_public_media_photo(asset: MediaAsset) -> PublicMediaPhoto:
    """Convert a MediaAsset into public responsive WebP URLs with intrinsic dimensions."""
    base = to_public_media_image(asset)
    return PublicMediaPhoto(
        thumb_url=base.thumb_url,
        medium_url=base.medium_url,
        large_url=base.large_url,
        width=asset.width,
        height=asset.height,
    )


def _resolve_cover_asset_id(workshop: Workshop) -> uuid.UUID | None:
    if workshop.cover_media_id is not None:
        return workshop.cover_media_id
    for item in workshop.media_items:
        if item.kind == WorkshopMediaKind.GALLERY.value:
            return item.media_asset_id
    return None


def _build_summary(
    workshop: Workshop,
    *,
    lang: str,
    cover_image: PublicMediaImage | None,
) -> PublicWorkshopSummary:
    return PublicWorkshopSummary(
        slug=workshop.slug,
        name=localized_field(workshop, "name", lang),
        tagline=localized_field(workshop, "tagline", lang) or None,
        artisan_name=workshop.artisan_name,
        address=localized_field(workshop, "address", lang),
        opening_hours=workshop.opening_hours,
        is_open_now=workshop.is_open_now,
        has_experience=workshop.has_experience,
        supports_vietqr=workshop.supports_vietqr,
        latitude=float(workshop.latitude) if workshop.latitude is not None else None,
        longitude=float(workshop.longitude) if workshop.longitude is not None else None,
        cover_image=cover_image,
    )


class PublicWorkshopService:
    """Query and localize publicly visible verified workshops without leaking owner secrets."""

    def __init__(
        self,
        *,
        workshop_repository: WorkshopRepository,
        media_repository: MediaRepository,
    ) -> None:
        self._workshops = workshop_repository
        self._media = media_repository

    def _hydrate_summaries(
        self,
        workshops: list[Workshop],
        *,
        lang: str,
    ) -> list[PublicWorkshopSummary]:
        if not workshops:
            return []

        cover_ids: list[uuid.UUID] = []
        cover_by_workshop: dict[uuid.UUID, uuid.UUID] = {}
        for ws in workshops:
            asset_id = _resolve_cover_asset_id(ws)
            if asset_id is not None:
                cover_by_workshop[ws.id] = asset_id
                cover_ids.append(asset_id)

        unique_cover_ids = list(dict.fromkeys(cover_ids))
        assets_by_id = {
            asset.id: asset for asset in self._media.get_assets_by_ids(unique_cover_ids)
        }

        items: list[PublicWorkshopSummary] = []
        for ws in workshops:
            cover_id = cover_by_workshop.get(ws.id)
            asset = assets_by_id.get(cover_id) if cover_id is not None else None
            cover_image = to_public_media_image(asset) if asset is not None else None
            items.append(_build_summary(ws, lang=lang, cover_image=cover_image))
        return items

    def list_featured_workshops(
        self,
        *,
        lang: str = DEFAULT_LANG,
        limit: int = 3,
    ) -> list[PublicWorkshopSummary]:
        """Return localized featured verified workshops for the exhibition homepage."""
        resolved_lang = normalize_lang(lang)
        workshops = self._workshops.list_featured_public_workshops(limit=limit)
        return self._hydrate_summaries(workshops, lang=resolved_lang)

    def list_workshops(
        self,
        *,
        lang: str = DEFAULT_LANG,
        q: str | None = None,
        open_now: bool | None = None,
        has_experience: bool | None = None,
        page: int = 1,
        page_size: int = 12,
    ) -> PublicWorkshopPage:
        """List verified and active workshops with localized fields and cover WebP URLs."""
        resolved_lang = normalize_lang(lang)
        safe_page = max(1, page)
        safe_page_size = max(1, min(page_size, 50))
        workshops, total = self._workshops.list_public_workshops(
            q=q,
            open_now=open_now,
            has_experience=has_experience,
            page=safe_page,
            page_size=safe_page_size,
        )
        items = self._hydrate_summaries(workshops, lang=resolved_lang)

        total_pages = max(1, math.ceil(total / safe_page_size)) if total > 0 else 1
        return PublicWorkshopPage(
            items=items,
            page=safe_page,
            page_size=safe_page_size,
            total=total,
            total_pages=total_pages,
        )

    def get_workshop_by_slug(
        self,
        slug: str,
        *,
        lang: str = DEFAULT_LANG,
    ) -> PublicWorkshopDetail | None:
        """Fetch and localize a single verified, active workshop profile by slug."""
        resolved_lang = normalize_lang(lang)
        ws = self._workshops.get_public_by_slug(slug)
        if ws is None:
            return None

        asset_ids: list[uuid.UUID] = []
        if ws.cover_media_id is not None:
            asset_ids.append(ws.cover_media_id)
        for item in ws.media_items:
            asset_ids.append(item.media_asset_id)

        unique_ids = list(dict.fromkeys(asset_ids))
        assets_by_id = {asset.id: asset for asset in self._media.get_assets_by_ids(unique_ids)}

        gallery_photos: list[PublicMediaPhoto] = []
        certificate_photos: list[PublicMediaPhoto] = []
        seen_gallery_ids: set[uuid.UUID] = set()

        if ws.cover_media_id is not None and ws.cover_media_id in assets_by_id:
            cover_asset = assets_by_id[ws.cover_media_id]
            gallery_photos.append(to_public_media_photo(cover_asset))
            seen_gallery_ids.add(ws.cover_media_id)

        for item in ws.media_items:
            asset = assets_by_id.get(item.media_asset_id)
            if asset is None:
                continue
            if item.kind == WorkshopMediaKind.GALLERY.value:
                if item.media_asset_id not in seen_gallery_ids:
                    gallery_photos.append(to_public_media_photo(asset))
                    seen_gallery_ids.add(item.media_asset_id)
            elif item.kind == WorkshopMediaKind.CERTIFICATE.value:
                certificate_photos.append(to_public_media_photo(asset))

        cover_photo = gallery_photos[0] if gallery_photos else None
        summary = _build_summary(ws, lang=resolved_lang, cover_image=cover_photo)
        return PublicWorkshopDetail(
            slug=summary.slug,
            name=summary.name,
            tagline=summary.tagline,
            artisan_name=summary.artisan_name,
            address=summary.address,
            opening_hours=summary.opening_hours,
            is_open_now=summary.is_open_now,
            has_experience=summary.has_experience,
            latitude=summary.latitude,
            longitude=summary.longitude,
            phone=ws.phone,
            history=localized_field(ws, "history", resolved_lang),
            experience_desc=localized_field(ws, "experience_desc", resolved_lang) or None,
            cover_image=cover_photo,
            gallery_photos=gallery_photos,
            certificate_photos=certificate_photos,
        )

    def get_map_data(
        self,
        *,
        lang: str = DEFAULT_LANG,
        q: str | None = None,
        open_now: bool | None = None,
        has_experience: bool | None = None,
    ) -> MapDataPayload:
        """Return localized map pins for verified, active workshops with coordinates."""
        resolved_lang = normalize_lang(lang)
        workshops = self._workshops.list_public_map_workshops(
            q=q,
            open_now=open_now,
            has_experience=has_experience,
        )

        cover_ids: list[uuid.UUID] = []
        cover_by_workshop: dict[uuid.UUID, uuid.UUID] = {}
        for ws in workshops:
            asset_id = _resolve_cover_asset_id(ws)
            if asset_id is not None:
                cover_by_workshop[ws.id] = asset_id
                cover_ids.append(asset_id)

        unique_cover_ids = list(dict.fromkeys(cover_ids))
        assets_by_id = {
            asset.id: asset for asset in self._media.get_assets_by_ids(unique_cover_ids)
        }

        items: list[MapWorkshopItem] = []
        for ws in workshops:
            if ws.latitude is None or ws.longitude is None:
                continue
            cover_id = cover_by_workshop.get(ws.id)
            asset = assets_by_id.get(cover_id) if cover_id is not None else None
            items.append(
                MapWorkshopItem(
                    id=str(ws.id),
                    slug=ws.slug,
                    name=localized_field(ws, "name", resolved_lang),
                    artisan_name=ws.artisan_name,
                    opening_hours=ws.opening_hours,
                    is_open_now=ws.is_open_now,
                    has_experience=ws.has_experience,
                    experience_desc=localized_field(ws, "experience_desc", resolved_lang) or None,
                    latitude=float(ws.latitude),
                    longitude=float(ws.longitude),
                    thumb_url=_media_url(asset.thumb_path) if asset is not None else None,
                    medium_url=_media_url(asset.medium_path) if asset is not None else None,
                    profile_url=f"/xuong/{ws.slug}",
                )
            )

        return MapDataPayload(
            center=[MAP_DEFAULT_CENTER[0], MAP_DEFAULT_CENTER[1]],
            zoom=MAP_DEFAULT_ZOOM,
            workshops=items,
        )
