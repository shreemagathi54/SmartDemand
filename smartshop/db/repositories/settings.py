"""SQL for the single-row shop settings table."""

from __future__ import annotations

from typing import Any

from smartshop.db.repositories._util import update_columns

SETTINGS_COLUMNS = frozenset({"shop_name", "storage_capacity_litres", "review_period_months", "default_budget_paise"})


def get_settings(conn) -> dict[str, Any]:
    return dict(conn.execute("SELECT * FROM shop_settings WHERE id = 1").fetchone())


def update_settings(conn, changes: dict[str, Any]) -> None:
    if changes:
        update_columns(conn, "shop_settings", 1, changes, SETTINGS_COLUMNS)
        conn.execute("UPDATE shop_settings SET updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = 1")
