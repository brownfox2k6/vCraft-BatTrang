"""Lightweight PWA endpoints: Web App Manifest, Service Worker, and offline fallback page."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates

from app.core.templating import STATIC_DIR
from app.i18n import Lang
from app.i18n.catalog import translate
from app.routers.dependencies import get_request_lang, get_templates

router = APIRouter(tags=["web-pwa"])
_SERVICE_WORKER_PATH = STATIC_DIR / "js" / "sw.js"

_WEB_APP_MANIFEST: dict[str, object] = {
    "name": "vCraft Bát Tràng",
    "short_name": "vCraft",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "theme_color": "#1E4E79",
    "background_color": "#FBF7F0",
    "icons": [
        {
            "src": "/static/img/icon-192.png",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/static/img/icon-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/static/img/icon-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
        {
            "src": "/static/img/favicon.svg",
            "sizes": "any",
            "type": "image/svg+xml",
            "purpose": "any",
        },
    ],
}


@router.get("/manifest.webmanifest")
def web_app_manifest() -> JSONResponse:
    """Serve the Web App Manifest describing vCraft Bát Tràng for home-screen installation."""
    return JSONResponse(
        content=_WEB_APP_MANIFEST,
        media_type="application/manifest+json",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/sw.js")
def service_worker_script() -> Response:
    """Serve the Service Worker from root scope with no-cache so browsers check for updates."""
    return Response(
        content=_SERVICE_WORKER_PATH.read_text(encoding="utf-8"),
        media_type="application/javascript; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "Service-Worker-Allowed": "/",
        },
    )


@router.get("/offline", response_class=HTMLResponse)
def offline_fallback_page(
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> HTMLResponse:
    """Render the bilingual offline fallback page with recently cached QR batch links."""
    return templates.TemplateResponse(
        request=request,
        name="offline.html",
        context={
            "page_title": translate("pwa.offline.page_title", lang),
        },
    )
