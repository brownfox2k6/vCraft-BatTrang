"""Shared geographic coordinate parsing and validation helpers."""

import math
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

COORD_QUANTUM = Decimal("0.000001")


def parse_coordinate(
    raw: int | float | str | None,
    *,
    minimum: int,
    maximum: int,
) -> Decimal | None:
    """Validate and round a geographic coordinate to 6 decimal places.

    Returns ``None`` for blank/unset values and raises ``ValueError`` for non-finite
    (``NaN``, ``Infinity``), boolean, non-numeric, or out-of-range inputs.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError("invalid_coordinate")
    if isinstance(raw, int):
        text_value = str(raw)
    elif isinstance(raw, float):
        if not math.isfinite(raw):
            raise ValueError("invalid_coordinate")
        text_value = repr(raw)
    elif isinstance(raw, str):
        text_value = raw.strip()
        if not text_value:
            return None
    else:
        raise ValueError("invalid_coordinate")

    try:
        dec = Decimal(text_value)
    except InvalidOperation as exc:
        raise ValueError("invalid_coordinate") from exc

    if not dec.is_finite():
        raise ValueError("invalid_coordinate")

    if dec < Decimal(minimum) or dec > Decimal(maximum):
        raise ValueError("out_of_range")

    try:
        rounded = dec.quantize(COORD_QUANTUM, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("invalid_coordinate") from exc

    if rounded < Decimal(minimum) or rounded > Decimal(maximum):
        raise ValueError("out_of_range")
    return rounded
