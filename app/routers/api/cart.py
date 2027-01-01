"""Public/buyer read-only cart preview API router (/api/cart/preview)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.responses import ApiResponse
from app.i18n import Lang
from app.routers.dependencies import get_cart_service, get_request_lang
from app.services.cart_service import CartPreviewPayload, CartPreviewRequest, CartService

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.post("/preview", response_model=ApiResponse[CartPreviewPayload])
def preview_cart(
    payload: CartPreviewRequest,
    request: Request,
    service: Annotated[CartService, Depends(get_cart_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[CartPreviewPayload]:
    """Recompute cart prices, stock warnings, and per-workshop shipping fees from PostgreSQL."""
    data = service.preview_cart(payload.items, lang=lang)
    return ApiResponse(data=data)
