"""Money and percentage helpers. Amounts are integer paise (D-002); GST is basis points (D-003).

Why integers: 0.1 + 0.2 != 0.3 in binary floating point. Parsing goes through Decimal so
"8.50" becomes exactly 850 paise.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from smartshop.core.errors import ValidationError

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
