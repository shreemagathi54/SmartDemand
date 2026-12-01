"""Append-only audit trail writer and reader.

Values are stored as JSON. Callers must not pass secrets; audit rows hold business data
(prices, quantities, names of products/suppliers), never customer details.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def _to_json(value: dict[str, Any] | None) -> str | None:
    if value is None:
        return None
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def record(conn: sqlite3.Connection, entity: str, entity_id: int | None, action: str,
           before: dict[str, Any] | None = None, after: dict[str, Any] | None = None,
           reason: str = "") -> int:
    """Insert one audit event and return its id. Call inside the same transaction as the change."""
    cur = conn.execute(
        "INSERT INTO audit_log (entity, entity_id, action, before_json, after_json, reason) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (entity, entity_id, action, _to_json(before), _to_json(after), reason))
    return cur.lastrowid


def history(conn: sqlite3.Connection, entity: str, entity_id: int | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM audit_log WHERE entity = ?"
    params: list[Any] = [entity]
    if entity_id is not None:
        sql += " AND entity_id = ?"
        params.append(entity_id)
    rows = conn.execute(sql + " ORDER BY id", params).fetchall()
    return [{**dict(r),
             "before": json.loads(r["before_json"]) if r["before_json"] else None,
             "after": json.loads(r["after_json"]) if r["after_json"] else None} for r in rows]


def search(conn: sqlite3.Connection, text: str = "", entities: list[str] | None = None,
           actions: list[str] | None = None, date_from: str | None = None, date_to: str | None = None,
           limit: int = 500) -> list[dict[str, Any]]:
    """Newest first. `text` matches the entity, action, reason or the stored before/after values."""
    where, params = [], []
    if text.strip():
        like = "%" + text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(entity LIKE ? ESCAPE '\\' OR action LIKE ? ESCAPE '\\' OR reason LIKE ? ESCAPE '\\' "
                     "OR COALESCE(before_json, '') LIKE ? ESCAPE '\\' OR COALESCE(after_json, '') LIKE ? ESCAPE '\\')")
        params += [like] * 5
    if entities:
        where.append(f"entity IN ({', '.join('?' for _ in entities)})"); params += entities
    if actions:
        where.append(f"action IN ({', '.join('?' for _ in actions)})"); params += actions
    if date_from:
        where.append("ts >= ?"); params.append(date_from)
    if date_to:
        where.append("ts < date(?, '+1 day')"); params.append(date_to)
    rows = conn.execute("SELECT * FROM audit_log " + ("WHERE " + " AND ".join(where) if where else "") +
                        " ORDER BY id DESC LIMIT ?", [*params, int(limit)]).fetchall()
    return [{**dict(r),
             "before": json.loads(r["before_json"]) if r["before_json"] else None,
             "after": json.loads(r["after_json"]) if r["after_json"] else None} for r in rows]


def distinct_values(conn: sqlite3.Connection) -> tuple[list[str], list[str]]:
    entities = [r[0] for r in conn.execute("SELECT DISTINCT entity FROM audit_log ORDER BY entity")]
    actions = [r[0] for r in conn.execute("SELECT DISTINCT action FROM audit_log ORDER BY action")]
    return entities, actions
