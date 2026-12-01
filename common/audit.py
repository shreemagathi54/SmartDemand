"""Audit history (who changed what) and small helpers shared by the page logic.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any

from common import repositories as repo
from common.core import ConfirmationError, DuplicateError, NotFoundError, ValidationError
from common.files import parse_date


# ================================================================== shared helpers
# Helpers shared by services: turning low-level database errors into clear messages.

def require(record: dict[str, Any] | None, what: str, key: object) -> dict[str, Any]:
    if record is None:
        raise NotFoundError(f"{what} {key} does not exist.")
    return record


def confirm_matches(expected: str, typed: str | None, what: str) -> None:
    """Destructive actions require the user to type the exact name/SKU (case-insensitive)."""
    if (typed or "").strip().casefold() != expected.strip().casefold():
        raise ConfirmationError(f"Type the {what} '{expected}' exactly to confirm this permanent deletion.")


@contextmanager
def friendly_integrity_errors(field: str, duplicate_message: str):
    """Map constraint failures that slipped past validation to user-facing errors."""
    try:
        yield
    except sqlite3.IntegrityError as exc:
        msg = str(exc)
        if "UNIQUE" in msg:
            raise DuplicateError(field, duplicate_message) from exc
        if "FOREIGN KEY" in msg:
            raise ValidationError(field, "refers to a record that does not exist") from exc
        raise ValidationError(field, f"rejected by the database: {msg}") from exc


def changed_fields(before: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in updates.items() if before.get(k) != v}


# ================================================================== audit history
HIDDEN_FIELDS = {"phone"}
HIDDEN = "(hidden)"
MAX_ROWS = 2000

ENTITY_LABELS = {
    "category": "Category", "product": "Product", "variant": "Item (variant)", "supplier": "Supplier",
    "supplier_offer": "Supplier price", "stock_movement": "Stock movement", "stock_count": "Stock count",
    "purchase": "Purchase order", "sales_transaction": "Dated sale", "monthly_sales_total": "Monthly total",
    "import_batch": "Import", "forecast_run": "Forecast run", "recommendation_run": "Purchase plan",
    "recommendation_override": "Plan override", "shop_settings": "Shop settings", "database": "Database",
}
# Groups for the filter: (label, entities, actions or None for all)
GROUPS = {
    "Edits (catalogue, suppliers, prices, settings)": (["category", "product", "variant", "supplier", "supplier_offer",
                                                         "shop_settings"], None),
    "Sales and imports": (["sales_transaction", "monthly_sales_total", "import_batch"], None),
    "Stock adjustments and counts": (["stock_movement", "stock_count"], None),
    "Purchases": (["purchase"], None),
    "Forecasts and plans": (["forecast_run", "recommendation_run"], None),
    "Owner overrides": (["recommendation_override"], None),
    "Backups and restores": (["database"], None),
}


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: (HIDDEN if k in HIDDEN_FIELDS and v not in (None, "") else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def _short(v: Any) -> str:
    text = "—" if v is None or v == "" else str(v)
    return text if len(text) <= 60 else text[:57] + "…"


def summarize(before: dict | None, after: dict | None) -> str:
    """'quantity: 4 → 6; reason: …' for changes; 'key=value, …' for creations or deletions."""
    raw_before, raw_after = before or {}, after or {}
    # Decide what changed on the real values, then hide private ones for display (a phone change must still
    # show as a change: "phone: (hidden) → (hidden)").
    shown_before, shown_after = redact(raw_before), redact(raw_after)
    if raw_before and raw_after:
        keys = [k for k in raw_after if raw_before.get(k) != raw_after.get(k)] + [k for k in raw_before if k not in raw_after]
        return ("; ".join(f"{k}: {_short(shown_before.get(k))} → {_short(shown_after.get(k))}" for k in keys)
                or "no field changed")
    side = shown_after or shown_before
    return ", ".join(f"{k}={_short(v)}" for k, v in side.items())


def search(conn, text: str = "", group: str | None = None, date_from: Any = None, date_to: Any = None,
           limit: int = 500) -> list[dict[str, Any]]:
    entities, actions = (GROUPS[group] if group else (None, None))
    try:
        d_from = parse_date(date_from).isoformat() if date_from else None
        d_to = parse_date(date_to).isoformat() if date_to else None
    except ValueError as exc:
        raise ValidationError("Dates", str(exc)) from None
    if d_from and d_to and d_from > d_to:
        raise ValidationError("Dates", "the 'from' date is after the 'to' date")
    limit = max(1, min(int(limit), MAX_ROWS))
    rows = repo.search(conn, text, entities, actions, d_from, d_to, limit)
    return [{"id": r["id"], "when_utc": r["ts"].replace("T", " ").rstrip("Z"), "entity": r["entity"],
             "what": f"{ENTITY_LABELS.get(r['entity'], r['entity'])}" + (f" #{r['entity_id']}" if r["entity_id"] else ""),
             "action": r["action"], "change": summarize(r["before"], r["after"]), "reason": r["reason"]}
            for r in rows]
