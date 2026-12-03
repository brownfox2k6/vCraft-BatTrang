"""Artisan Workspace REST API router (/api/artisan/*)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.core.responses import ApiError, ApiResponse
from app.i18n.catalog import translate
from app.models.auth import UserRole
from app.routers.auth_cookies import get_client_ip
from app.routers.dependencies import (
    get_artisan_batch_service,
    get_artisan_product_service,
    get_artisan_workshop_service,
    get_request_lang,
)
from app.routers.guards import require_roles_api
from app.services.artisan_batch_service import (
    ArtisanBatchCreateInput,
    ArtisanBatchError,
    ArtisanBatchItem,
    ArtisanBatchMilestoneItem,
    ArtisanBatchService,
    ArtisanBatchUpdateInput,
    ArtisanMilestoneCreateInput,
    ArtisanMilestoneUpdateInput,
)
from app.services.artisan_product_service import (
    ArtisanProductCreateInput,
    ArtisanProductError,
    ArtisanProductItem,
    ArtisanProductService,
    ArtisanProductUpdateInput,
)
from app.services.artisan_workshop_service import (
    ArtisanWorkshopError,
    ArtisanWorkshopProfile,
    ArtisanWorkshopService,
    ArtisanWorkshopUpdateInput,
)
from app.services.auth_service import AuthenticatedUser

router = APIRouter(prefix="/api/artisan", tags=["artisan"])


def _artisan_error_response(
    exc: ArtisanWorkshopError | ArtisanProductError | ArtisanBatchError,
    lang: str,
) -> JSONResponse:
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


@router.get("/products", response_model=ApiResponse[list[ArtisanProductItem]])
def list_artisan_products(
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanProductService, Depends(get_artisan_product_service)],
) -> ApiResponse[list[ArtisanProductItem]] | JSONResponse:
    """List ceramic products owned by the authenticated Artisan's verified workshop."""
    lang = get_request_lang(request)
    try:
        items = service.list_products_for_user(artisan, lang=lang)
    except ArtisanProductError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(data=items, meta={"total": len(items)})


@router.post("/products", response_model=ApiResponse[ArtisanProductItem], status_code=201)
def create_artisan_product(
    payload: ArtisanProductCreateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanProductService, Depends(get_artisan_product_service)],
) -> JSONResponse:
    """Create a ceramic product for the authenticated Artisan's workshop."""
    lang = get_request_lang(request)
    try:
        item = service.create_product_for_user(
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanProductError as exc:
        return _artisan_error_response(exc, lang)
    body = ApiResponse[ArtisanProductItem](
        data=item,
        meta={"message": translate("artisan_products.messages.create_success", lang)},
    )
    return JSONResponse(status_code=201, content=body.model_dump(mode="json"))


@router.patch("/products/{product_id}", response_model=ApiResponse[ArtisanProductItem])
def update_artisan_product(
    product_id: uuid.UUID,
    payload: ArtisanProductUpdateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanProductService, Depends(get_artisan_product_service)],
) -> ApiResponse[ArtisanProductItem] | JSONResponse:
    """Update an owned ceramic product (enforcing workshop ownership and media ownership)."""
    lang = get_request_lang(request)
    try:
        item = service.update_product_by_id(
            product_id,
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanProductError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(
        data=item,
        meta={"message": translate("artisan_products.messages.update_success", lang)},
    )


@router.delete("/products/{product_id}", response_model=ApiResponse[dict[str, str]])
def delete_artisan_product(
    product_id: uuid.UUID,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanProductService, Depends(get_artisan_product_service)],
) -> ApiResponse[dict[str, str]] | JSONResponse:
    """Delete an owned ceramic product."""
    lang = get_request_lang(request)
    try:
        deleted_slug = service.delete_product_by_id(
            product_id,
            artisan,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanProductError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(
        data={"id": str(product_id), "slug": deleted_slug},
        meta={"message": translate("artisan_products.messages.delete_success", lang)},
    )


@router.get("/batches", response_model=ApiResponse[list[ArtisanBatchItem]])
def list_artisan_batches(
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanBatchService, Depends(get_artisan_batch_service)],
) -> ApiResponse[list[ArtisanBatchItem]] | JSONResponse:
    """List production batches owned by the authenticated Artisan's verified workshop."""
    lang = get_request_lang(request)
    try:
        items = service.list_batches_for_user(artisan, lang=lang)
    except ArtisanBatchError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(data=items, meta={"total": len(items)})


@router.post("/batches", response_model=ApiResponse[ArtisanBatchItem], status_code=201)
def create_artisan_batch(
    payload: ArtisanBatchCreateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanBatchService, Depends(get_artisan_batch_service)],
) -> JSONResponse:
    """Create a new exhibition production batch for the authenticated Artisan's workshop."""
    lang = get_request_lang(request)
    try:
        item = service.create_batch_for_user(
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanBatchError as exc:
        return _artisan_error_response(exc, lang)
    body = ApiResponse[ArtisanBatchItem](
        data=item,
        meta={"message": translate("artisan_batches.messages.create_success", lang)},
    )
    return JSONResponse(status_code=201, content=body.model_dump(mode="json"))


@router.patch("/batches/{batch_id}", response_model=ApiResponse[ArtisanBatchItem])
def update_artisan_batch(
    batch_id: uuid.UUID,
    payload: ArtisanBatchUpdateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanBatchService, Depends(get_artisan_batch_service)],
) -> ApiResponse[ArtisanBatchItem] | JSONResponse:
    """Update an owned production batch (enforcing workshop, product, and media ownership)."""
    lang = get_request_lang(request)
    try:
        item = service.update_batch_by_id(
            batch_id,
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanBatchError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(
        data=item,
        meta={"message": translate("artisan_batches.messages.update_success", lang)},
    )


@router.delete("/batches/{batch_id}", response_model=ApiResponse[dict[str, str]])
def delete_artisan_batch(
    batch_id: uuid.UUID,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanBatchService, Depends(get_artisan_batch_service)],
) -> ApiResponse[dict[str, str]] | JSONResponse:
    """Delete an owned production batch."""
    lang = get_request_lang(request)
    try:
        deleted_code = service.delete_batch_by_id(
            batch_id,
            artisan,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanBatchError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(
        data={"id": str(batch_id), "batch_code": deleted_code},
        meta={"message": translate("artisan_batches.messages.delete_success", lang)},
    )


@router.post(
    "/batches/{batch_id}/milestones",
    response_model=ApiResponse[ArtisanBatchMilestoneItem],
    status_code=201,
)
def create_artisan_batch_milestone(
    batch_id: uuid.UUID,
    payload: ArtisanMilestoneCreateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanBatchService, Depends(get_artisan_batch_service)],
) -> JSONResponse:
    """Create a new milestone log entry inside an owned production batch."""
    lang = get_request_lang(request)
    try:
        item = service.create_milestone(
            batch_id,
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanBatchError as exc:
        return _artisan_error_response(exc, lang)
    body = ApiResponse[ArtisanBatchMilestoneItem](
        data=item,
        meta={"message": translate("artisan_batches.messages.milestone_create_success", lang)},
    )
    return JSONResponse(status_code=201, content=body.model_dump(mode="json"))


@router.patch(
    "/batches/{batch_id}/milestones/{milestone_id}",
    response_model=ApiResponse[ArtisanBatchMilestoneItem],
)
def update_artisan_batch_milestone(
    batch_id: uuid.UUID,
    milestone_id: uuid.UUID,
    payload: ArtisanMilestoneUpdateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanBatchService, Depends(get_artisan_batch_service)],
) -> ApiResponse[ArtisanBatchMilestoneItem] | JSONResponse:
    """Update a milestone log entry or reorder its sort_order inside an owned batch."""
    lang = get_request_lang(request)
    try:
        item = service.update_milestone(
            batch_id,
            milestone_id,
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanBatchError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(
        data=item,
        meta={"message": translate("artisan_batches.messages.milestone_update_success", lang)},
    )


@router.delete(
    "/batches/{batch_id}/milestones/{milestone_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_artisan_batch_milestone(
    batch_id: uuid.UUID,
    milestone_id: uuid.UUID,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[ArtisanBatchService, Depends(get_artisan_batch_service)],
) -> ApiResponse[dict[str, str]] | JSONResponse:
    """Delete a milestone log entry inside an owned production batch."""
    lang = get_request_lang(request)
    try:
        service.delete_milestone(
            batch_id,
            milestone_id,
            artisan,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except ArtisanBatchError as exc:
        return _artisan_error_response(exc, lang)
    return ApiResponse(
        data={"id": str(milestone_id), "batch_id": str(batch_id)},
        meta={"message": translate("artisan_batches.messages.milestone_delete_success", lang)},
    )
