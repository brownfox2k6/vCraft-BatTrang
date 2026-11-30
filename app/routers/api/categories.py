"""Public JSON API router for ceramic product categories (/api/categories)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.responses import ApiResponse
from app.i18n import Lang
from app.i18n.fallback import localized_field
from app.repositories.product_repository import ProductRepository
from app.routers.dependencies import get_product_repository, get_request_lang

router = APIRouter(prefix="/api/categories", tags=["categories"])


class PublicCategoryItem(BaseModel):
    """Localized ceramic product category payload."""

    id: uuid.UUID
    slug: str
    name_vi: str
    name_en: str
    name: str


@router.get("", response_model=ApiResponse[list[PublicCategoryItem]])
def list_public_categories(
    repository: Annotated[ProductRepository, Depends(get_product_repository)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[list[PublicCategoryItem]]:
    """Return ordered bilingual ceramic product categories."""
    categories = repository.list_categories()
    items = [
        PublicCategoryItem(
            id=cat.id,
            slug=cat.slug,
            name_vi=cat.name_vi,
            name_en=cat.name_en,
            name=localized_field(cat, "name", lang),
        )
        for cat in categories
    ]
    return ApiResponse[list[PublicCategoryItem]](data=items)
