"""Errors, money in paise, status codes and input validation shared by every page.
"""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal, InvalidOperation


# ================================================================== core
# Shared helpers: money (integer paise, INR formatting), dates (month keys), validation errors.
# Implemented from Phase 2/3. Must not import streamlit or sqlite3.


# ================================================================== errors
# Typed errors with messages a shop owner can act on.

class SmartShopError(Exception):
    """Base class for all expected application errors."""


class ValidationError(SmartShopError):
    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


class DuplicateError(ValidationError):
    """The record already exists (also the result of a double-clicked form)."""


class NotFoundError(SmartShopError):
    pass


class HistoryExistsError(SmartShopError):
    """Deletion refused because other records (sales, purchases, …) depend on this one."""

    def __init__(self, message: str, dependants: dict[str, int]):
        super().__init__(message)
        self.dependants = dependants


class ConfirmationError(SmartShopError):
    """A destructive action was not confirmed correctly."""


class DatabaseError(SmartShopError):
    """Base class for database-layer problems."""


class DatabaseNotFoundError(DatabaseError):
    pass


class DatabaseExistsError(DatabaseError):
    pass


class ModeMismatchError(DatabaseError):
    """A DEMO database was opened as REAL (or similar). Prevents mixing data."""


class UnsafePathError(DatabaseError):
    """A database path violates data separation (e.g. a TEST database inside data/real)."""


class SchemaTooNewError(DatabaseError):
    """The file was created by a newer version of the app."""


class MigrationError(DatabaseError):
    pass


class MigrationChecksumError(MigrationError):
    """An already-applied migration file was edited afterwards."""


class BackupError(DatabaseError):
    pass


class RestoreError(DatabaseError):
    pass


class DamagedDatabaseError(DatabaseError):
    """The database file exists but cannot be read as a database (damaged or not a database)."""


# ================================================================== money
# Money and percentage helpers. Amounts are integer paise; GST is basis points.
#
# Why integers: 0.1 + 0.2 != 0.3 in binary floating point. Parsing goes through Decimal so
# "8.50" becomes exactly 850 paise.

MAX_PAISE = 10_000_000_000  # ₹10 crore: a sanity ceiling against typing mistakes


def parse_rupees(field: str, text: str | int | float | Decimal, allow_zero: bool = True) -> int:
    """'1,250.50' / '₹8.5' / 8.5 -> paise. Rejects negatives, >2 decimals, non-numbers."""
    raw = str(text).strip().replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").strip()
    if raw == "":
        raise ValidationError(field, "enter an amount in rupees, e.g. 8.50")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValidationError(field, f"'{text}' is not a valid rupee amount") from None
    if not value.is_finite():
        raise ValidationError(field, f"'{text}' is not a valid rupee amount")
    if value < 0:
        raise ValidationError(field, "amount cannot be negative")
    if value == 0 and not allow_zero:
        raise ValidationError(field, "amount must be greater than zero")
    if value.as_tuple().exponent < -2 and value != value.quantize(Decimal("0.01")):
        raise ValidationError(field, "use at most 2 decimal places (paise)")
    paise = int(value * 100)
    if paise > MAX_PAISE:
        raise ValidationError(field, "amount is unrealistically large; check for a typing mistake")
    return paise


def parse_percent_bp(field: str, text: str | int | float | Decimal) -> int:
    """'18' / '12.5%' -> basis points (1800 / 1250). Range 0–100 %."""
    raw = str(text).strip().rstrip("%").strip()
    if raw == "":
        return 0
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValidationError(field, f"'{text}' is not a valid percentage") from None
    if not value.is_finite() or value < 0 or value > 100:
        raise ValidationError(field, "percentage must be between 0 and 100")
    if value != value.quantize(Decimal("0.01")):
        raise ValidationError(field, "use at most 2 decimal places")
    return int(value * 100)


def gst_inclusive(paise: int, gst_bp: int) -> int:
    """Amount including GST, rounded half up to the nearest paisa (same formula as the SQL view)."""
    return (paise * (10000 + gst_bp) + 5000) // 10000


def format_inr(paise: int | None) -> str:
    """Indian digit grouping: 12345678 paise -> '₹1,23,456.78'."""
    if paise is None:
        return "—"
    sign = "-" if paise < 0 else ""
    rupees, p = divmod(abs(int(paise)), 100)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    return f"{sign}₹{digits}.{p:02d}"


def format_percent_bp(bp: int) -> str:
    return f"{Decimal(bp) / 100:g}%"


# ================================================================== statuses
# Status codes stored in the database and the labels shown to people (single source).
#
# The variant code PAUSED is shown as "Temporarily Unavailable": the
# stored code predates the label and renaming it would require rebuilding a referenced table.

VARIANT_STATUS_LABELS: dict[str, str] = {
    "ACTIVE": "Active",
    "PAUSED": "Temporarily Unavailable",
    "DISCONTINUED": "Discontinued",
}
VARIANT_STATUSES = frozenset(VARIANT_STATUS_LABELS)
LABEL_TO_VARIANT_STATUS = {label: code for code, label in VARIANT_STATUS_LABELS.items()}

PURCHASE_STATUS_LABELS: dict[str, str] = {"ORDERED": "Ordered", "RECEIVED": "Received", "CANCELLED": "Cancelled"}

MOVEMENT_KIND_LABELS: dict[str, str] = {
    "OPENING": "Opening stock",
    "SALE": "Sale",
    "PURCHASE_RECEIPT": "Purchase received",
    "ADJUSTMENT": "Manual adjustment",
    "RECONCILIATION": "Stock-count correction",
}


def variant_status_label(code: str) -> str:
    return VARIANT_STATUS_LABELS.get(code, code)


# ================================================================== validation
# Small input validators. Each returns a clean value or raises ValidationError(field, message).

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
