"""Shared helpers for repositories (SQL lives only in smartshop/db/repositories)."""

from __future__ import annotations

import sqlite3
from typing import Any


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def update_columns(conn: sqlite3.Connection, table: str, row_id: int, changes: dict[str, Any],
                   allowed: frozenset[str]) -> None:
    """UPDATE only whitelisted columns. Column names never come from user input."""
    if not changes:
        return
    unknown = set(changes) - allowed
    if unknown:
        raise ValueError(f"Columns not updatable on {table}: {sorted(unknown)}")
    cols = sorted(changes)
    assignments = ", ".join(f"{c} = ?" for c in cols)
    conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", [changes[c] for c in cols] + [row_id])


def like_pattern(text: str) -> str:
    """Escape LIKE wildcards in user text, wrap for substring search (use ESCAPE '\\')."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def count_where(conn: sqlite3.Connection, tables_and_columns: dict[str, str], value: int) -> dict[str, int]:
    """Count rows referencing `value` in each table.column; only non-zero counts are returned."""
    counts = {}
    for table, column in tables_and_columns.items():
        n = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", (value,)).fetchone()[0]
        if n:
            counts[table] = n
    return counts
