"""Small input validators. Each returns a clean value or raises ValidationError(field, message)."""

from __future__ import annotations

import math
from datetime import date

from smartshop.core.errors import ValidationError


def text(field: str, value: object, max_len: int = 120, required: bool = True) -> str:
    cleaned = " ".join(str(value or "").split())  # trim and collapse inner whitespace
    if required and not cleaned:
        raise ValidationError(field, "cannot be blank")
    if len(cleaned) > max_len:
        raise ValidationError(field, f"must be at most {max_len} characters")
    return cleaned


def sku(field: str, value: object) -> str:
    cleaned = text(field, value, max_len=40).upper().replace(" ", "-")
    if not all(c.isalnum() or c in "-_./" for c in cleaned):
        raise ValidationError(field, "use only letters, digits and - _ . /")
    return cleaned


def integer(field: str, value: object, minimum: int | None = None, maximum: int | None = None) -> int:
    if isinstance(value, bool):
        raise ValidationError(field, "must be a whole number")
    if isinstance(value, float):
        if not math.isfinite(value) or value != int(value):
            raise ValidationError(field, "must be a whole number")
        value = int(value)
    if isinstance(value, str):
        s = value.strip().replace(",", "")
        if not s.lstrip("-").isdigit():
            raise ValidationError(field, f"'{value}' is not a whole number")
        value = int(s)
    if not isinstance(value, int):
        raise ValidationError(field, "must be a whole number")
    if minimum is not None and value < minimum:
        raise ValidationError(field, f"must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValidationError(field, f"must be at most {maximum}")
    return value


def positive_number(field: str, value: object, maximum: float | None = None) -> float:
    try:
        number = float(str(value).strip())
    except ValueError:
        raise ValidationError(field, f"'{value}' is not a number") from None
    if not math.isfinite(number) or number <= 0:
        raise ValidationError(field, "must be greater than zero")
    if maximum is not None and number > maximum:
        raise ValidationError(field, f"must be at most {maximum}")
    return number


def iso_date(field: str, value: object, allow_future: bool = False, today: date | None = None) -> str:
    if isinstance(value, date):
        d = value
    else:
        try:
            d = date.fromisoformat(str(value).strip())
        except ValueError:
            raise ValidationError(field, f"'{value}' is not a valid date (use YYYY-MM-DD)") from None
    if not allow_future and d > (today or date.today()):
        raise ValidationError(field, "cannot be in the future")
    return d.isoformat()


def choice(field: str, value: object, allowed: set[str] | frozenset[str]) -> str:
    v = str(value or "").strip().upper()
    if v not in allowed:
        raise ValidationError(field, f"must be one of: {', '.join(sorted(allowed))}")
    return v


def litres_from_cm(length_cm: float, width_cm: float, height_cm: float) -> float:
    """Box volume in litres (1 litre = 1000 cm³) — helps owners estimate storage per unit."""
    dims = [positive_number(n, v) for n, v in (("length", length_cm), ("width", width_cm), ("height", height_cm))]
    return round(dims[0] * dims[1] * dims[2] / 1000, 4)
