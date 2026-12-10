"""Management Board (Admin) REST API endpoints (/api/admin/*)."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import JSONResponse, Response

from app.core.responses import ApiError, ApiResponse
from app.i18n.catalog import translate
from app.i18n.formatting import format_datetime
from app.models.auth import UserRole
from app.routers.auth_cookies import get_client_ip
from app.routers.dependencies import (
    get_admin_workshop_review_service,
    get_admin_workshop_service,
    get_audit_service,
    get_community_post_service,
    get_request_lang,
)
from app.routers.guards import require_roles_api
from app.services.admin_workshop_review_service import (
    AdminReviewError,
    AdminWorkshopApplicationItem,
    AdminWorkshopReviewService,
    RejectApplicationInput,
    ReviewApplicationResult,
)
from app.services.admin_workshop_service import (
    AdminWorkshopError,
    AdminWorkshopItem,
    AdminWorkshopService,
    LockWorkshopInput,
    ProvisionWorkshopInput,
    ProvisionWorkshopResult,
    WorkshopStatusUpdateResult,
)
from app.services.audit_service import AuditLogEntry, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.community_post_service import (
    CommunityPostError,
    CommunityPostItem,
    CommunityPostService,
    CreateCommunityPostInput,
    PatchCommunityPostInput,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _community_post_error_response(exc: CommunityPostError, lang: str) -> JSONResponse:
    field_errors = {field: translate(key, lang) for field, key in exc.field_errors.items()}
    meta: dict[str, object] = {"field_errors": field_errors} if field_errors else {}
    body = ApiResponse[None](
        meta=meta,
        error=ApiError(code=exc.code, message=translate(exc.message_key, lang)),
    )
    return JSONResponse(status_code=exc.status_code, content=body.model_dump(mode="json"))


def _serialize_community_post(item: CommunityPostItem, lang: str) -> CommunityPostItem:
    """Add locale-aware display values to the Admin news API representation."""
    return item.model_copy(
        update={"published_at_display": format_datetime(item.published_at, lang)}
    )


@router.get("/news", response_model=ApiResponse[list[CommunityPostItem]])
def list_admin_news(
    request: Request,
    _admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    service: Annotated[CommunityPostService, Depends(get_community_post_service)],
    category: Annotated[str | None, Query()] = None,
    visibility: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
) -> ApiResponse[list[CommunityPostItem]]:
    """List all community posts, including internal posts, for Admin management."""
    lang = get_request_lang(request)
    items = service.list_posts(category=category, visibility=visibility, q=q)
    return ApiResponse(
        data=[_serialize_community_post(item, lang) for item in items],
        meta={"count": len(items)},
    )


@router.post("/news", status_code=201, response_model=ApiResponse[CommunityPostItem])
def create_admin_news(
    payload: CreateCommunityPostInput,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    service: Annotated[CommunityPostService, Depends(get_community_post_service)],
) -> ApiResponse[CommunityPostItem] | JSONResponse:
    """Create and immediately publish a community post to its selected audience."""
    lang = get_request_lang(request)
    try:
        item = service.create_post(
            payload=payload,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except CommunityPostError as exc:
        return _community_post_error_response(exc, lang)
    return ApiResponse(data=_serialize_community_post(item, lang))


@router.patch("/news/{post_id}", response_model=ApiResponse[CommunityPostItem])
def update_admin_news(
    post_id: uuid.UUID,
    payload: PatchCommunityPostInput,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    service: Annotated[CommunityPostService, Depends(get_community_post_service)],
) -> ApiResponse[CommunityPostItem] | JSONResponse:
    """Update community post fields while preserving its slug and publication time."""
    lang = get_request_lang(request)
    try:
        item = service.update_post(
            post_id=post_id,
            payload=payload,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except CommunityPostError as exc:
        return _community_post_error_response(exc, lang)
    return ApiResponse(data=_serialize_community_post(item, lang))


@router.delete("/news/{post_id}", status_code=204, response_class=Response, response_model=None)
def delete_admin_news(
    post_id: uuid.UUID,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    service: Annotated[CommunityPostService, Depends(get_community_post_service)],
) -> Response | JSONResponse:
    """Permanently delete a community post and record its audit event."""
    lang = get_request_lang(request)
    try:
        service.delete_post(
            post_id=post_id,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except CommunityPostError as exc:
        return _community_post_error_response(exc, lang)
    return Response(status_code=204)


def _admin_error_response(exc: AdminReviewError | AdminWorkshopError, lang: str) -> JSONResponse:
    field_errors = {field: translate(key, lang) for field, key in exc.field_errors.items()}
    meta: dict[str, object] = {"field_errors": field_errors} if field_errors else {}
    body = ApiResponse[None](
        meta=meta,
        error=ApiError(code=exc.code, message=translate(exc.message_key, lang)),
    )
    return JSONResponse(status_code=exc.status_code, content=body.model_dump(mode="json"))


@router.get("/audit-logs", response_model=ApiResponse[list[AuditLogEntry]])
def list_audit_logs(
    request: Request,
    response: Response,
    _admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    audit_service: Annotated[AuditService, Depends(get_audit_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    action: Annotated[str | None, Query()] = None,
    actor_email: str | None = None,
    target_type: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> ApiResponse[list[AuditLogEntry]]:
    """Return recent security and administrative audit log entries for Admin inspection."""
    entries, total = audit_service.list_recent(
        limit=limit,
        offset=offset,
        action=action,
        actor_email=actor_email,
        target_type=target_type,
        from_date=from_date,
        to_date=to_date,
    )
    lang = get_request_lang(request)
    for entry in entries:
        entry.created_at_display = format_datetime(entry.created_at, lang)
    response.headers["Cache-Control"] = "private, no-store"
    return ApiResponse(
        data=entries,
        meta={"limit": limit, "offset": offset, "count": len(entries), "total": total},
    )


@router.get(
    "/workshop-applications",
    response_model=ApiResponse[list[AdminWorkshopApplicationItem]],
)
def list_workshop_applications(
    request: Request,
    _admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
    status: Annotated[str, Query()] = "pending",
) -> ApiResponse[list[AdminWorkshopApplicationItem]] | JSONResponse:
    """List household workshop applications filtered by status with per-status counts."""
    lang = get_request_lang(request)
    try:
        items, counts = review_service.list_applications(status_filter=status)
    except AdminReviewError as exc:
        return _admin_error_response(exc, lang)
    return ApiResponse(
        data=items,
        meta={
            "status": status.strip().lower(),
            "count": len(items),
            "counts": counts.model_dump(mode="json"),
        },
    )


@router.post(
    "/workshop-applications/{application_id}/approve",
    response_model=ApiResponse[ReviewApplicationResult],
)
def approve_workshop_application(
    application_id: uuid.UUID,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
) -> ApiResponse[ReviewApplicationResult] | JSONResponse:
    """Approve a pending application, activate its Artisan owner, and create a verified Workshop."""
    lang = get_request_lang(request)
    try:
        result = review_service.approve_application(
            application_id=application_id,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except AdminReviewError as exc:
        return _admin_error_response(exc, lang)
    return ApiResponse(data=result)


@router.post(
    "/workshop-applications/{application_id}/reject",
    response_model=ApiResponse[ReviewApplicationResult],
)
def reject_workshop_application(
    application_id: uuid.UUID,
    payload: RejectApplicationInput,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
) -> ApiResponse[ReviewApplicationResult] | JSONResponse:
    """Reject a pending application with a mandatory reason while keeping the user inactive."""
    lang = get_request_lang(request)
    try:
        result = review_service.reject_application(
            application_id=application_id,
            reason=payload.reason,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except AdminReviewError as exc:
        return _admin_error_response(exc, lang)
    return ApiResponse(data=result)


@router.get("/workshops", response_model=ApiResponse[list[AdminWorkshopItem]])
def list_admin_workshops(
    request: Request,
    _admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    workshop_service: Annotated[AdminWorkshopService, Depends(get_admin_workshop_service)],
    q: Annotated[str | None, Query()] = None,
    status: Annotated[str, Query()] = "all",
) -> ApiResponse[list[AdminWorkshopItem]] | JSONResponse:
    """List verified and locked workshops with search/status filters and counts."""
    lang = get_request_lang(request)
    try:
        items, counts = workshop_service.list_workshops(q=q, status_filter=status)
    except AdminWorkshopError as exc:
        return _admin_error_response(exc, lang)
    return ApiResponse(
        data=items,
        meta={
            "q": (q or "").strip(),
            "status": status.strip().lower() or "all",
            "count": len(items),
            "counts": counts.model_dump(mode="json"),
        },
    )


@router.post(
    "/workshops",
    status_code=201,
    response_model=ApiResponse[ProvisionWorkshopResult],
)
def provision_admin_workshop(
    payload: ProvisionWorkshopInput,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    workshop_service: Annotated[AdminWorkshopService, Depends(get_admin_workshop_service)],
) -> ApiResponse[ProvisionWorkshopResult] | JSONResponse:
    """Directly create an active Artisan user and Verified Workshop without prior application."""
    lang = get_request_lang(request)
    try:
        result = workshop_service.provision_workshop(
            payload=payload,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except AdminWorkshopError as exc:
        return _admin_error_response(exc, lang)
    return ApiResponse(data=result)


@router.post(
    "/workshops/{workshop_id}/lock",
    response_model=ApiResponse[WorkshopStatusUpdateResult],
)
def lock_admin_workshop(
    workshop_id: uuid.UUID,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    workshop_service: Annotated[AdminWorkshopService, Depends(get_admin_workshop_service)],
    payload: Annotated[LockWorkshopInput | None, Body()] = None,
) -> ApiResponse[WorkshopStatusUpdateResult] | JSONResponse:
    """Lock a workshop and revoke all active Artisan sessions immediately."""
    lang = get_request_lang(request)
    try:
        result = workshop_service.lock_workshop(
            workshop_id=workshop_id,
            reason=payload.reason if payload is not None else None,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except AdminWorkshopError as exc:
        return _admin_error_response(exc, lang)
    return ApiResponse(data=result)


@router.post(
    "/workshops/{workshop_id}/unlock",
    response_model=ApiResponse[WorkshopStatusUpdateResult],
)
def unlock_admin_workshop(
    workshop_id: uuid.UUID,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    workshop_service: Annotated[AdminWorkshopService, Depends(get_admin_workshop_service)],
) -> ApiResponse[WorkshopStatusUpdateResult] | JSONResponse:
    """Unlock a workshop and re-enable its Artisan owner account."""
    lang = get_request_lang(request)
    try:
        result = workshop_service.unlock_workshop(
            workshop_id=workshop_id,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except AdminWorkshopError as exc:
        return _admin_error_response(exc, lang)
    return ApiResponse(data=result)
