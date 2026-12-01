"""Service powering instant bilingual header autocomplete suggestions."""

from pydantic import BaseModel

from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.fallback import pick_localized
from app.i18n.formatting import format_currency
from app.repositories.search_repository import SearchRepository

MAX_QUERY_LENGTH = 100
MAX_PRODUCT_SUGGESTIONS = 5
MAX_WORKSHOP_SUGGESTIONS = 3


def _thumb_url(thumb_path: str | None) -> str | None:
    if not thumb_path:
        return None
    return f"/media/{thumb_path.lstrip('/')}"


class ProductSuggestionItem(BaseModel):
    """Single localized ceramic product suggestion returned by /api/search/suggest."""

    slug: str
    name: str
    price_formatted: str
    workshop_name: str
    thumb_url: str | None
    url: str


class WorkshopSuggestionItem(BaseModel):
    """Single localized verified workshop suggestion returned by /api/search/suggest."""

    slug: str
    name: str
    artisan_name: str
    is_verified: bool
    thumb_url: str | None
    url: str


class SearchSuggestionsPayload(BaseModel):
    """Grouped product and workshop suggestions returned by GET /api/search/suggest."""

    products: list[ProductSuggestionItem]
    workshops: list[WorkshopSuggestionItem]


class SearchSuggestService:
    """Fast-path validated, localized autocomplete suggestions for public catalog & workshops."""

    def __init__(self, *, repository: SearchRepository) -> None:
        self._repository = repository

    def suggest(
        self,
        q: str | None,
        *,
        lang: str = DEFAULT_LANG,
    ) -> SearchSuggestionsPayload:
        """Return localized suggestions, or fast-empty when query length is outside 1..100."""
        cleaned = (q or "").strip()
        if not cleaned or len(cleaned) > MAX_QUERY_LENGTH:
            return SearchSuggestionsPayload(products=[], workshops=[])

        resolved_lang = normalize_lang(lang)
        product_rows = self._repository.suggest_products(cleaned, limit=MAX_PRODUCT_SUGGESTIONS)
        workshop_rows = self._repository.suggest_workshops(cleaned, limit=MAX_WORKSHOP_SUGGESTIONS)

        products = [
            ProductSuggestionItem(
                slug=row.slug,
                name=pick_localized(row.name_vi, row.name_en, resolved_lang),
                price_formatted=format_currency(row.price_vnd, resolved_lang),
                workshop_name=pick_localized(
                    row.workshop_name_vi,
                    row.workshop_name_en,
                    resolved_lang,
                ),
                thumb_url=_thumb_url(row.thumb_path),
                url=f"/san-pham/{row.slug}",
            )
            for row in product_rows
        ]
        workshops = [
            WorkshopSuggestionItem(
                slug=row.slug,
                name=pick_localized(row.name_vi, row.name_en, resolved_lang),
                artisan_name=row.artisan_name,
                is_verified=row.is_verified,
                thumb_url=_thumb_url(row.thumb_path),
                url=f"/xuong/{row.slug}",
            )
            for row in workshop_rows
        ]
        return SearchSuggestionsPayload(products=products, workshops=workshops)
