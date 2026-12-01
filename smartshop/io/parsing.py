"""Interpret single raw cell values (stage 2 helpers). Each parser returns a clean value or
raises ValueError with a short, user-readable reason; the import service attaches row/column.

Date policy (DECISION_LOG D-036): ISO 2026-03-05, or day-first 05-03-2026 / 05/03/2026 /
05.03.2026 (Indian convention), or a real Excel date cell, or an Excel serial number.
Month-first (US) dates are not accepted, because 05/03 would be silently misread.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_EXCEL_EPOCH = date(1899, 12, 30)


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def parse_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 20000 <= value <= 80000 and float(value).is_integer():          # Excel serial (1954–2119)
            return _EXCEL_EPOCH + timedelta(days=int(value))
        raise ValueError(f"'{value}' is a number, not a date")
    s = _text(value)
    if not s:
        raise ValueError("date is missing")
    s = s.split(" ")[0].split("T")[0]                                   # drop a time part
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return date.fromisoformat(s)
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", s)
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = re.fullmatch(r"(\d{1,2})[- ]([A-Za-z]{3,9})[- ](\d{4})", s)      # 05-Mar-2026
        if m and m.group(2)[:3].lower() in _MONTHS:
            return date(int(m.group(3)), _MONTHS[m.group(2)[:3].lower()], int(m.group(1)))
    except ValueError:
        raise ValueError(f"'{s}' is not a real calendar date") from None
    raise ValueError(f"'{s}' is not a recognised date; use YYYY-MM-DD or DD-MM-YYYY")


def parse_month(value: Any) -> str:
    """-> 'YYYY-MM'. Accepts 2026-03, 03-2026, 03/2026, Mar-2026, March 2026, or a date (any day)."""
    if isinstance(value, (datetime, date)):
        d = value.date() if isinstance(value, datetime) else value
        return f"{d.year:04d}-{d.month:02d}"
    s = _text(value)
    if not s:
        raise ValueError("month is missing")
    m = re.fullmatch(r"(\d{4})[-/](\d{1,2})", s)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{1,2})[-/](\d{4})", s)
        if m:
            year, month = int(m.group(2)), int(m.group(1))
        else:
            m = re.fullmatch(r"([A-Za-z]{3,9})[-\s']+(\d{4})", s)
            if m and m.group(1)[:3].lower() in _MONTHS:
                year, month = int(m.group(2)), _MONTHS[m.group(1)[:3].lower()]
            else:
                try:
                    d = parse_date(s)
                except ValueError:
                    raise ValueError(f"'{s}' is not a recognised month; use YYYY-MM (e.g. 2026-03)") from None
                return f"{d.year:04d}-{d.month:02d}"
    if not 1 <= month <= 12 or not 1900 <= year <= 2200:
        raise ValueError(f"'{s}' is not a real month")
    return f"{year:04d}-{month:02d}"


def parse_quantity(value: Any, allow_zero: bool) -> int:
    if isinstance(value, bool):
        raise ValueError("quantity must be a whole number")
    if isinstance(value, int):
        q = value
    elif isinstance(value, float):
        if value != value or not value.is_integer():
            raise ValueError(f"'{value:g}' is not a whole number")
        q = int(value)
    else:
        s = _text(value).replace(",", "")
        if not s:
            raise ValueError("quantity is missing")
        if re.fullmatch(r"-?\d+(\.0+)?", s):
            q = int(float(s))
        elif re.fullmatch(r"-?\d*\.\d+", s):
            raise ValueError(f"'{_text(value)}' is not a whole number")
        else:
            raise ValueError(f"'{_text(value)}' is not a number")
    if q < 0:
        raise ValueError("quantity cannot be negative")
    if q == 0 and not allow_zero:
        raise ValueError("quantity must be at least 1 for a sale")
    if q > 1_000_000:
        raise ValueError("quantity is unrealistically large; check for a typing mistake")
    return q


def parse_optional_price_paise(value: Any) -> int | None:
    from decimal import Decimal, InvalidOperation
    if value is None or _text(value) == "":
        return None
    s = _text(value).replace(",", "").replace("₹", "").strip()
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"'{_text(value)}' is not a valid price") from None
    if not d.is_finite() or d < 0:
        raise ValueError("price cannot be negative")
    if d != d.quantize(Decimal("0.01")):
        raise ValueError("price has more than 2 decimal places")
    return int(d * 100)


def month_label(month: str) -> str:
    """'2026-03' -> 'March 2026' for messages."""
    y, m = month.split("-")
    return f"{datetime(int(y), int(m), 1):%B %Y}"
