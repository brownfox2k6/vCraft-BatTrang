"""Public JSON API router for verified Bát Tràng ceramic workshops (/api/workshops)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.responses import ApiResponse
from app.i18n import Lang
from app.routers.dependencies import get_public_workshop_service, get_request_lang
from app.services.public_workshop_service import (
    MapDataPayload,
    PublicWorkshopService,
    PublicWorkshopSummary,
)

router = APIRouter(prefix="/api/workshops", tags=["workshops"])


def parse_optional_bool_query(raw: str | None, *, field_name: str) -> bool | None:
    """Parse an optional boolean query parameter, treating empty strings as unset."""
    if raw is None or not raw.strip():
        return None
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise HTTPException(status_code=422, detail=f"Invalid boolean parameter: {field_name}")


def parse_bounded_int_query(
    raw: str | None,
    *,
    field_name: str,
    default: int,
    minimum: int,
    maximum: int | None = None,
) -> int:
    """Parse an integer query parameter, treating empty strings as the default value."""
    if raw is None or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid integer parameter: {field_name}",
        ) from exc
    if parsed < minimum or (maximum is not None and parsed > maximum):
        raise HTTPException(
            status_code=422,
            detail=f"Out-of-range parameter: {field_name}",
        )
    return parsed


@router.get("", response_model=ApiResponse[list[PublicWorkshopSummary]])
def list_public_workshops(
    service: Annotated[PublicWorkshopService, Depends(get_public_workshop_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    q: Annotated[str | None, Query(max_length=120)] = None,
    open_now: Annotated[str | None, Query()] = None,
    has_experience: Annotated[str | None, Query()] = None,
    page: Annotated[str | None, Query()] = None,
    page_size: Annotated[str | None, Query()] = None,
) -> ApiResponse[list[PublicWorkshopSummary]]:
    """Return paginated verified and active workshops localized to the active language."""
    resolved_open_now = parse_optional_bool_query(open_now, field_name="open_now")
    resolved_has_exp = parse_optional_bool_query(has_experience, field_name="has_experience")
    resolved_page = parse_bounded_int_query(page, field_name="page", default=1, minimum=1)
    resolved_page_size = parse_bounded_int_query(
        page_size,
        field_name="page_size",
        default=12,
        minimum=1,
        maximum=50,
    )
    result = service.list_workshops(
        lang=lang,
        q=q,
        open_now=resolved_open_now,
        has_experience=resolved_has_exp,
        page=resolved_page,
        page_size=resolved_page_size,
    )
    return ApiResponse[list[PublicWorkshopSummary]](
        data=result.items,
        meta={
            "page": result.page,
            "page_size": result.page_size,
            "total": result.total,
        },
    )


@router.get("/map", response_model=ApiResponse[MapDataPayload])
def get_public_workshops_map(
    service: Annotated[PublicWorkshopService, Depends(get_public_workshop_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    q: Annotated[str | None, Query(max_length=120)] = None,
    open_now: Annotated[str | None, Query()] = None,
    has_experience: Annotated[str | None, Query()] = None,
) -> ApiResponse[MapDataPayload]:
    """Return map center, zoom, and localized pins for verified active workshops."""
    cleaned_q = (q or "").strip() or None
    resolved_open_now = parse_optional_bool_query(open_now, field_name="open_now")
    resolved_has_exp = parse_optional_bool_query(has_experience, field_name="has_experience")
    payload = service.get_map_data(
        lang=lang,
        q=cleaned_q,
        open_now=resolved_open_now,
        has_experience=resolved_has_exp,
    )
    return ApiResponse[MapDataPayload](
        data=payload,
        meta={
            "total": len(payload.workshops),
            "filters": {
                "q": cleaned_q,
                "open_now": resolved_open_now,
                "has_experience": resolved_has_exp,
            },
        },
    )
