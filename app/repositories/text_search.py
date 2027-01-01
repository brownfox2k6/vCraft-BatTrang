"""Shared helpers for accent- and case-insensitive PostgreSQL search predicates."""

from typing import cast

from sqlalchemy import ColumnElement, func
from sqlalchemy.sql.elements import SQLColumnExpression


def escape_like_term(raw: str) -> str:
    """Escape SQL LIKE wildcard and escape characters so input matches literally."""
    return raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_like_pattern(raw: str) -> str:
    """Wrap an escaped search term in leading/trailing SQL LIKE wildcards."""
    return f"%{escape_like_term(raw)}%"


def folded_ilike(
    column: SQLColumnExpression[str | None],
    pattern: str,
) -> ColumnElement[bool]:
    """Accent- and case-insensitive LIKE match using PostgreSQL fold_vietnamese()."""
    return cast(
        ColumnElement[bool],
        func.fold_vietnamese(func.coalesce(column, "")).like(
            func.fold_vietnamese(pattern),
            escape="\\",
        ),
    )
