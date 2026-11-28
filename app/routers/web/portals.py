"""Role-protected SSR workspace portal shells (/nghe-nhan and /quan-tri)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.i18n import Lang
from app.i18n.catalog import translate
from app.i18n.formatting import format_datetime
from app.models.auth import UserRole
from app.routers.dependencies import (
    get_admin_workshop_review_service,
    get_request_lang,
    get_templates,
)
from app.routers.guards import require_roles_web
from app.services.admin_workshop_review_service import (
    AdminWorkshopApplicationItem,
    AdminWorkshopReviewService,
)
from app.services.auth_service import AuthenticatedUser

router = APIRouter(tags=["web-portals"])

_VALID_STATUS_FILTERS: frozenset[str] = frozenset({"pending", "approved", "rejected", "all"})


def build_admin_sidebar(lang: Lang, *, active_href: str) -> list[dict[str, object]]:
    """Build synchronized Management Board navigation links shared across /quan-tri/* pages."""
    return [
        {
            "label": translate("portals.admin.nav_overview", lang),
            "href": "/quan-tri",
            "active": active_href == "/quan-tri",
        },
        {
            "label": translate("portals.admin.nav_approvals", lang),
            "href": "/quan-tri/ho-so-cho-duyet",
            "active": active_href == "/quan-tri/ho-so-cho-duyet",
        },
    ]


def _serialize_bootstrap_item(item: AdminWorkshopApplicationItem, lang: Lang) -> dict[str, object]:
    payload = item.model_dump(mode="json")
    payload["submitted_at_display"] = format_datetime(item.created_at, lang)
    payload["reviewed_at_display"] = (
        format_datetime(item.reviewed_at, lang) if item.reviewed_at else None
    )
    return payload


@router.get("/nghe-nhan", response_class=HTMLResponse)
def artisan_portal(
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> HTMLResponse:
    """Render the Artisan workspace portal shell (strictly Artisan role)."""
    return templates.TemplateResponse(
        request=request,
        name="portals/artisan.html",
        context={
            "page_title": translate("portals.artisan.page_title", lang),
            "workspace_role_label": translate("portals.artisan.role_label", lang),
            "sidebar_items": [
                {
                    "label": translate("portals.artisan.nav_overview", lang),
                    "href": "/nghe-nhan",
                    "active": True,
                }
            ],
            "portal_user": artisan,
        },
    )


@router.get("/quan-tri", response_class=HTMLResponse)
def admin_portal(
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> HTMLResponse:
    """Render the Management Board workspace portal shell (strictly Admin role)."""
    counts = review_service.get_counts()
    return templates.TemplateResponse(
        request=request,
        name="portals/admin.html",
        context={
            "page_title": translate("portals.admin.page_title", lang),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(lang, active_href="/quan-tri"),
            "portal_user": admin,
            "counts": counts,
        },
    )


@router.get("/quan-tri/ho-so-cho-duyet", response_class=HTMLResponse)
def admin_workshop_applications_page(
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    status: Annotated[str, Query()] = "pending",
) -> HTMLResponse:
    """Render the Admin household workshop application moderation dashboard."""
    normalized_status = status.strip().lower()
    if normalized_status not in _VALID_STATUS_FILTERS:
        normalized_status = "pending"

    applications, counts = review_service.list_applications(status_filter=normalized_status)
    bootstrap_payload = {
        "lang": lang,
        "status": normalized_status,
        "counts": counts.model_dump(mode="json"),
        "items": [_serialize_bootstrap_item(item, lang) for item in applications],
        "i18n": {
            "statusLabels": {
                "pending": translate("admin_review.status.pending", lang),
                "approved": translate("admin_review.status.approved", lang),
                "rejected": translate("admin_review.status.rejected", lang),
            },
            "emptyMessages": {
                "pending": translate("admin_review.empty.pending", lang),
                "approved": translate("admin_review.empty.approved", lang),
                "rejected": translate("admin_review.empty.rejected", lang),
                "all": translate("admin_review.empty.all", lang),
            },
            "badges": {
                "verified": translate("admin_review.badges.verified", lang),
                "open_now": translate("admin_review.badges.open_now", lang),
                "has_experience": translate("admin_review.badges.has_experience", lang),
            },
            "fields": {
                "code": translate("admin_review.fields.code", lang),
                "slug": translate("admin_review.fields.slug", lang),
                "artisan": translate("admin_review.fields.artisan", lang),
                "email": translate("admin_review.fields.email", lang),
                "phone": translate("admin_review.fields.phone", lang),
                "address": translate("admin_review.fields.address", lang),
                "opening_hours": translate("admin_review.fields.opening_hours", lang),
                "coordinates": translate("admin_review.fields.coordinates", lang),
                "submitted_at": translate("admin_review.fields.submitted_at", lang),
                "reviewed_at": translate("admin_review.fields.reviewed_at", lang),
                "history": translate("admin_review.fields.history", lang),
                "experience": translate("admin_review.fields.experience", lang),
                "rejection_reason": translate("admin_review.fields.rejection_reason", lang),
                "workshop_photos": translate("admin_review.fields.workshop_photos", lang),
                "certificate_photos": translate("admin_review.fields.certificate_photos", lang),
                "no_photos": translate("admin_review.fields.no_photos", lang),
            },
            "actions": {
                "approve": translate("admin_review.actions.approve", lang),
                "approving": translate("admin_review.actions.approving", lang),
                "reject_toggle": translate("admin_review.actions.reject_toggle", lang),
                "confirm_reject": translate("admin_review.actions.confirm_reject", lang),
                "rejecting": translate("admin_review.actions.rejecting", lang),
                "cancel_reject": translate("admin_review.actions.cancel_reject", lang),
                "view_photo_aria": translate("admin_review.actions.view_photo_aria", lang),
            },
            "rejectForm": {
                "reason_label": translate("admin_review.reject_form.reason_label", lang),
                "reason_placeholder": translate(
                    "admin_review.reject_form.reason_placeholder", lang
                ),
                "reason_hint": translate("admin_review.reject_form.reason_hint", lang),
            },
            "lightbox": {
                "caption_workshop": translate("admin_review.lightbox.caption_workshop", lang),
                "caption_certificate": translate("admin_review.lightbox.caption_certificate", lang),
            },
            "messages": {
                "approved_success": translate("admin_review.messages.approved_success", lang),
                "rejected_success": translate("admin_review.messages.rejected_success", lang),
                "load_failed": translate("admin_review.messages.load_failed", lang),
                "review_failed": translate("admin_review.messages.review_failed", lang),
            },
            "errors": {
                "reason_invalid": translate("admin_review.errors.reason_invalid", lang),
            },
        },
    }

    return templates.TemplateResponse(
        request=request,
        name="admin/workshop_applications.html",
        context={
            "page_title": translate("admin_review.page_title", lang),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(lang, active_href="/quan-tri/ho-so-cho-duyet"),
            "portal_user": admin,
            "initial_status": normalized_status,
            "counts": counts,
            "applications": applications,
            "bootstrap_payload": bootstrap_payload,
        },
    )
