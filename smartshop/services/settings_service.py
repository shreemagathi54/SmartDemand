"""Shop settings (single row): name, storage capacity, review period, default budget."""

from __future__ import annotations

from typing import Any

from smartshop.core import validation as v
from smartshop.core.errors import ValidationError
from smartshop.db.connection import transaction
from smartshop.db.repositories import audit
from smartshop.db.repositories import settings as repo
from smartshop.services._common import changed_fields


def get_settings(conn) -> dict[str, Any]:
    return repo.get_settings(conn)


def update_settings(conn, *, shop_name: str | None = None, storage_capacity_litres: float | None = None,
                    review_period_months: int | None = None, default_budget_paise: int | None = None) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if shop_name is not None:
        updates["shop_name"] = v.text("Shop name", shop_name, max_len=80)
    if storage_capacity_litres is not None:
        try:
            cap = float(storage_capacity_litres)
        except (TypeError, ValueError):
            raise ValidationError("Storage capacity", f"'{storage_capacity_litres}' is not a number") from None
        if not (0 <= cap <= 1_000_000):
            raise ValidationError("Storage capacity", "must be between 0 and 1,000,000 litres")
        updates["storage_capacity_litres"] = cap
    if review_period_months is not None:
        updates["review_period_months"] = v.integer("Review period (months)", review_period_months, minimum=1, maximum=6)
    if default_budget_paise is not None:
        updates["default_budget_paise"] = v.integer("Default budget (paise)", default_budget_paise, minimum=0)
    with transaction(conn):
        before = repo.get_settings(conn)
        diff = changed_fields(before, updates)
        if diff:
            repo.update_settings(conn, diff)
            audit.record(conn, "shop_settings", 1, "UPDATE", {k: before[k] for k in diff}, diff)
    return diff
