"""Artisan Workspace REST API router (/api/artisan/*)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.core.responses import ApiError, ApiResponse
from app.i18n.catalog import translate
from app.models.auth import UserRole
from app.routers.auth_cookies import get_client_ip
from app.routers.dependencies import get_artisan_workshop_service, get_request_lang
from app.routers.guards import require_roles_api
from app.services.artisan_workshop_service import (
    ArtisanWorkshopError,
    ArtisanWorkshopProfile,
    ArtisanWorkshopService,
    ArtisanWorkshopUpdateInput,
)
from app.services.auth_service import AuthenticatedUser

router = APIRouter(prefix="/api/artisan", tags=["artisan"])


def _artisan_error_response(exc: ArtisanWorkshopError, lang: str) -> JSONResponse:
    field_errors = {field: translate(key, lang) for field, key in exc.field_errors.items()}
    meta: dict[str, object] = {"field_errors": field_errors} if field_errors else {}
    body = ApiResponse[None](
        meta=meta,
        error=ApiError(code=exc.code, message=translate(exc.message_key, lang)),
    )
    return JSONResponse(status_code=exc.status_code, content=body.model_dump(mode="json"))


@router.get("/workshop", response_model=ApiResponse[ArtisanWorkshopProfile])
def get_artisan_workshop(
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanWorkshopService, Depends(get_artisan_workshop_service)],
) -> ApiResponse[ArtisanWorkshopProfile] | JSONResponse:
    """Return the authenticated Artisan's verified workshop profile with ordered media."""
    lang = get_request_lang(request)
    try:
        profile = service.get_profile_for_user(artisan)
    except ArtisanWorkshopError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(data=profile)


@router.patch("/workshop", response_model=ApiResponse[ArtisanWorkshopProfile])
def update_artisan_workshop(
    payload: ArtisanWorkshopUpdateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanWorkshopService, Depends(get_artisan_workshop_service)],
) -> ApiResponse[ArtisanWorkshopProfile] | JSONResponse:
    """Update the authenticated Artisan's workshop profile and sync public views."""
    lang = get_request_lang(request)
    try:
        profile = service.update_profile_for_user(
            artisan,
            payload,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanWorkshopError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(
        data=profile,
        meta={"message": translate("artisan_profile.messages.save_success", lang)},
    )


@router.patch("/workshops/{workshop_id}", response_model=ApiResponse[ArtisanWorkshopProfile])
def update_artisan_workshop_by_id(
    workshop_id: uuid.UUID,
    payload: ArtisanWorkshopUpdateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanWorkshopService, Depends(get_artisan_workshop_service)],
) -> ApiResponse[ArtisanWorkshopProfile] | JSONResponse:
    """Update a workshop by ID after enforcing ownership isolation via require_owner_or_admin."""
    lang = get_request_lang(request)
    try:
        profile = service.update_profile_by_id(
            workshop_id,
            artisan,
            payload,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanWorkshopError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(
        data=profile,
        meta={"message": translate("artisan_profile.messages.save_success", lang)},
    )
