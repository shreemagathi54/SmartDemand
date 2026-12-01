"""Searchable audit history (Phase 9). Reads the append-only audit_log; never changes it.

Each row is shown as: when, what (entity + id), action, a readable change summary and the reason.
Contact details are hidden in the history and its exports (D-064): supplier phone numbers are business
data needed in Shop Settings, not in a history someone may print or send.
"""

from __future__ import annotations

from typing import Any

from smartshop.core.errors import ValidationError
from smartshop.db.repositories import audit as repo
from smartshop.io.parsing import parse_date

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
