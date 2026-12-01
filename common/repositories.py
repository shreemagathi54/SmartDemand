"""All SQL for the shop records: catalogue, suppliers, stock, purchases, sales, audit, settings.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any


# ================================================================== repositories
# Parameterised SQL per entity (catalogue, suppliers, sales, inventory, purchases,
# forecasts, recommendations, audit, settings). Implemented from Phase 2 onward.


# ================================================================== shared helpers
# Shared helpers for repositories (SQL lives only in common/repositories.py).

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


# ================================================================== audit
# Append-only audit trail writer and reader.
#
# Values are stored as JSON. Callers must not pass secrets; audit rows hold business data
# (prices, quantities, names of products/suppliers), never customer details.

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


# ================================================================== settings
# SQL for the single-row shop settings table.

SETTINGS_COLUMNS = frozenset({"shop_name", "storage_capacity_litres", "review_period_months", "default_budget_paise"})


def get_settings(conn) -> dict[str, Any]:
    return dict(conn.execute("SELECT * FROM shop_settings WHERE id = 1").fetchone())


def update_settings(conn, changes: dict[str, Any]) -> None:
    if changes:
        update_columns(conn, "shop_settings", 1, changes, SETTINGS_COLUMNS)
        conn.execute("UPDATE shop_settings SET updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = 1")


# ================================================================== suppliers
# SQL for suppliers and supplier offers (the current price list = estimated costs).

SUPPLIER_COLUMNS = frozenset({"name", "phone", "notes", "is_active"})
OFFER_COLUMNS = frozenset({"unit_cost_paise", "gst_rate_bp", "pack_size", "min_order_packs",
                           "lead_time_days", "is_available", "is_preferred", "price_includes_gst"})
# Unit price including GST, whichever basis the owner entered (round half up per unit; display/ranking only).
UNIT_CASH_SQL = ("CASE {o}.price_includes_gst WHEN 1 THEN {o}.unit_cost_paise "
                 "ELSE ({o}.unit_cost_paise * (10000 + {o}.gst_rate_bp) + 5000) / 10000 END")
SUPPLIER_DEPENDANTS = {"supplier_offer": "supplier_id", "purchase": "supplier_id"}
OFFER_DEPENDANTS = {"recommendation_line": "supplier_offer_id"}


def insert_supplier(conn, name: str, phone: str, notes: str) -> int:
    return conn.execute("INSERT INTO supplier (name, phone, notes) VALUES (?, ?, ?)", (name, phone, notes)).lastrowid


def get_supplier(conn, supplier_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM supplier WHERE id = ?", (supplier_id,)).fetchone())


def find_supplier_by_name(conn, name: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM supplier WHERE name = ?", (name,)).fetchone())


def list_suppliers(conn, include_inactive: bool = True) -> list[dict[str, Any]]:
    sql = ("SELECT s.*, COUNT(o.id) AS offer_count FROM supplier s "
           "LEFT JOIN supplier_offer o ON o.supplier_id = s.id ")
    if not include_inactive:
        sql += "WHERE s.is_active = 1 "
    return rows_to_dicts(conn.execute(sql + "GROUP BY s.id ORDER BY s.name").fetchall())


def update_supplier(conn, supplier_id: int, changes: dict[str, Any]) -> None:
    update_columns(conn, "supplier", supplier_id, changes, SUPPLIER_COLUMNS)


def delete_supplier(conn, supplier_id: int) -> None:
    conn.execute("DELETE FROM supplier WHERE id = ?", (supplier_id,))


def supplier_dependant_counts(conn, supplier_id: int) -> dict[str, int]:
    return count_where(conn, SUPPLIER_DEPENDANTS, supplier_id)


# ---------------------------------------------------------------- offers
def insert_offer(conn, variant_id: int, supplier_id: int, unit_cost_paise: int, gst_rate_bp: int,
                 pack_size: int, min_order_packs: int, lead_time_days: int, is_available: int,
                 is_preferred: int, price_includes_gst: int = 0) -> int:
    return conn.execute(
        "INSERT INTO supplier_offer (variant_id, supplier_id, unit_cost_paise, gst_rate_bp, pack_size, "
        "min_order_packs, lead_time_days, is_available, is_preferred, price_includes_gst) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (variant_id, supplier_id, unit_cost_paise, gst_rate_bp, pack_size, min_order_packs,
         lead_time_days, is_available, is_preferred, price_includes_gst)).lastrowid


def get_offer(conn, offer_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute(
        "SELECT o.*, s.name AS supplier_name, s.is_active AS supplier_active FROM supplier_offer o "
        "JOIN supplier s ON s.id = o.supplier_id WHERE o.id = ?", (offer_id,)).fetchone())


def find_offer(conn, variant_id: int, supplier_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM supplier_offer WHERE variant_id = ? AND supplier_id = ?",
                                    (variant_id, supplier_id)).fetchone())


def offers_for_variant(conn, variant_id: int) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT o.*, s.name AS supplier_name, s.is_active AS supplier_active, "
        + UNIT_CASH_SQL.format(o="o") + " AS unit_cost_incl_gst_paise, "
        "(o.is_available = 1 AND s.is_active = 1) AS is_usable "
        "FROM supplier_offer o JOIN supplier s ON s.id = o.supplier_id "
        "WHERE o.variant_id = ? ORDER BY o.is_preferred DESC, s.name", (variant_id,)).fetchall())


def offers_for_supplier(conn, supplier_id: int) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT o.*, v.sku, v.label, p.name AS product_name FROM supplier_offer o "
        "JOIN variant v ON v.id = o.variant_id JOIN product p ON p.id = v.product_id "
        "WHERE o.supplier_id = ? ORDER BY p.name, v.label", (supplier_id,)).fetchall())


def update_offer(conn, offer_id: int, changes: dict[str, Any]) -> None:
    if changes:
        changes = {**changes}
        update_columns(conn, "supplier_offer", offer_id, changes, OFFER_COLUMNS)
        conn.execute("UPDATE supplier_offer SET updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
                     (offer_id,))


def clear_preferred(conn, variant_id: int) -> None:
    conn.execute("UPDATE supplier_offer SET is_preferred = 0 WHERE variant_id = ? AND is_preferred = 1", (variant_id,))


def delete_offer(conn, offer_id: int) -> None:
    conn.execute("DELETE FROM supplier_offer WHERE id = ?", (offer_id,))


def delete_offers_for_variant(conn, variant_id: int) -> list[dict[str, Any]]:
    offers = rows_to_dicts(conn.execute("SELECT * FROM supplier_offer WHERE variant_id = ?", (variant_id,)).fetchall())
    conn.execute("DELETE FROM supplier_offer WHERE variant_id = ?", (variant_id,))
    return offers


def offer_dependant_counts(conn, offer_id: int) -> dict[str, int]:
    return count_where(conn, OFFER_DEPENDANTS, offer_id)


def all_offers(conn) -> list[dict[str, Any]]:
    """Every offer with supplier status (for purchase planning)."""
    return rows_to_dicts(conn.execute(
        "SELECT o.*, s.name AS supplier_name, s.is_active AS supplier_active, "
        "(o.is_available = 1 AND s.is_active = 1) AS is_usable "
        "FROM supplier_offer o JOIN supplier s ON s.id = o.supplier_id ORDER BY o.variant_id, o.id").fetchall())


# ================================================================== catalogue
# SQL for categories, products and variants.

PRODUCT_COLUMNS = frozenset({"category_id", "name", "description"})
VARIANT_COLUMNS = frozenset({"product_id", "sku", "label", "unit", "storage_litres_per_unit",
                             "safety_stock", "status"})

# Records that make up a variant's history: if any exist, the variant may not be deleted.
VARIANT_HISTORY_REFERENCES = {
    "sales_transaction": "variant_id",
    "monthly_sales_total": "variant_id",
    "stock_movement": "variant_id",
    "stock_count": "variant_id",
    "purchase_line": "variant_id",
    "forecast_evaluation": "variant_id",
    "forecast_result": "variant_id",
    "recommendation_line": "variant_id",
}


# ---------------------------------------------------------------- categories
def insert_category(conn: sqlite3.Connection, name: str) -> int:
    return conn.execute("INSERT INTO category (name) VALUES (?)", (name,)).lastrowid


def get_category(conn, category_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM category WHERE id = ?", (category_id,)).fetchone())


def find_category_by_name(conn, name: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM category WHERE name = ?", (name,)).fetchone())


def list_categories(conn) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT c.id, c.name, COUNT(p.id) AS product_count FROM category c "
        "LEFT JOIN product p ON p.category_id = c.id GROUP BY c.id ORDER BY c.name").fetchall())


def rename_category(conn, category_id: int, name: str) -> None:
    conn.execute("UPDATE category SET name = ? WHERE id = ?", (name, category_id))


def delete_category(conn, category_id: int) -> None:
    conn.execute("DELETE FROM category WHERE id = ?", (category_id,))


def category_product_count(conn, category_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM product WHERE category_id = ?", (category_id,)).fetchone()[0]


# ---------------------------------------------------------------- products
def insert_product(conn, category_id: int, name: str, description: str) -> int:
    return conn.execute("INSERT INTO product (category_id, name, description) VALUES (?, ?, ?)",
                        (category_id, name, description)).lastrowid


def get_product(conn, product_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute(
        "SELECT p.*, c.name AS category_name FROM product p JOIN category c ON c.id = p.category_id "
        "WHERE p.id = ?", (product_id,)).fetchone())


def find_product(conn, category_id: int, name: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM product WHERE category_id = ? AND name = ?",
                                    (category_id, name)).fetchone())


def list_products(conn) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT p.id, p.name, p.description, c.name AS category_name, p.category_id, "
        "COUNT(v.id) AS variant_count, "
        "SUM(CASE WHEN v.status <> 'DISCONTINUED' THEN 1 ELSE 0 END) AS live_variant_count "
        "FROM product p JOIN category c ON c.id = p.category_id LEFT JOIN variant v ON v.product_id = p.id "
        "GROUP BY p.id ORDER BY c.name, p.name").fetchall())


def update_product(conn, product_id: int, changes: dict[str, Any]) -> None:
    update_columns(conn, "product", product_id, changes, PRODUCT_COLUMNS)


def delete_product(conn, product_id: int) -> None:
    conn.execute("DELETE FROM product WHERE id = ?", (product_id,))


def variant_ids_for_product(conn, product_id: int) -> list[int]:
    return [r[0] for r in conn.execute("SELECT id FROM variant WHERE product_id = ? ORDER BY id", (product_id,))]


# ---------------------------------------------------------------- variants
def insert_variant(conn, product_id: int, sku: str, label: str, unit: str, storage_litres_per_unit: float,
                   safety_stock: int, status: str) -> int:
    return conn.execute(
        "INSERT INTO variant (product_id, sku, label, unit, storage_litres_per_unit, safety_stock, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (product_id, sku, label, unit, storage_litres_per_unit, safety_stock, status)).lastrowid


def get_variant(conn, variant_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute(
        "SELECT v.*, p.name AS product_name, c.id AS category_id, c.name AS category_name "
        "FROM variant v JOIN product p ON p.id = v.product_id JOIN category c ON c.id = p.category_id "
        "WHERE v.id = ?", (variant_id,)).fetchone())


def find_variant_by_sku(conn, sku: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM variant WHERE sku = ?", (sku,)).fetchone())


def find_variant_by_label(conn, product_id: int, label: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM variant WHERE product_id = ? AND label = ?",
                                    (product_id, label)).fetchone())


def update_variant(conn, variant_id: int, changes: dict[str, Any]) -> None:
    update_columns(conn, "variant", variant_id, changes, VARIANT_COLUMNS)


def delete_variant(conn, variant_id: int) -> None:
    conn.execute("DELETE FROM variant WHERE id = ?", (variant_id,))


def variant_history_counts(conn, variant_id: int) -> dict[str, int]:
    return count_where(conn, VARIANT_HISTORY_REFERENCES, variant_id)


def search_variants(conn, text: str = "", category_id: int | None = None,
                    statuses: frozenset[str] | None = None) -> list[dict[str, Any]]:
    """Catalogue listing with stock, on-order and the best usable supplier price.

    Best offer = preferred available offer from an active supplier, otherwise the cheapest
    available one including GST. Its cost is an ESTIMATE from the price list (FR-14).
    """
    where, params = [], []
    if text.strip():
        where.append("(p.name LIKE ? ESCAPE '\\' OR v.label LIKE ? ESCAPE '\\' "
                     "OR v.sku LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\')")
        params += [like_pattern(text.strip())] * 4
    if category_id is not None:
        where.append("c.id = ?")
        params.append(category_id)
    if statuses:
        where.append(f"v.status IN ({', '.join('?' for _ in statuses)})")
        params += sorted(statuses)
    cash = UNIT_CASH_SQL.format(o="so")      # unit price incl. GST, whichever basis was entered
    sql = f"""
        WITH usable AS (
            SELECT so.*, s.name AS supplier_name,
                   {cash} AS unit_cost_incl_gst_paise,
                   ROW_NUMBER() OVER (PARTITION BY so.variant_id
                                      ORDER BY so.is_preferred DESC, {cash} ASC, so.id) AS rn
            FROM supplier_offer so JOIN supplier s ON s.id = so.supplier_id
            WHERE so.is_available = 1 AND s.is_active = 1
        )
        SELECT v.id, v.sku, v.label, v.unit, v.status, v.safety_stock, v.storage_litres_per_unit,
               p.id AS product_id, p.name AS product_name, c.id AS category_id, c.name AS category_name,
               COALESCE(st.stock_qty, 0) AS stock_qty, COALESCE(oo.on_order_qty, 0) AS on_order_qty,
               u.supplier_name AS best_supplier, u.pack_size AS best_pack_size,
               u.min_order_packs AS best_min_order_packs,
               u.unit_cost_paise AS est_unit_cost_paise, u.gst_rate_bp AS est_gst_rate_bp, u.price_includes_gst AS est_price_includes_gst,
               u.unit_cost_incl_gst_paise AS est_unit_cost_incl_gst_paise,
               (SELECT COUNT(*) FROM usable x WHERE x.variant_id = v.id) AS usable_offer_count
        FROM variant v
        JOIN product p ON p.id = v.product_id
        JOIN category c ON c.id = p.category_id
        LEFT JOIN v_variant_stock st ON st.variant_id = v.id
        LEFT JOIN v_on_order oo ON oo.variant_id = v.id
        LEFT JOIN usable u ON u.variant_id = v.id AND u.rn = 1
        {"WHERE " + " AND ".join(where) if where else ""}
        ORDER BY c.name, p.name, v.label
    """
    return rows_to_dicts(conn.execute(sql, params).fetchall())


def variants_by_sku(conn) -> dict[str, dict[str, Any]]:
    """All variants keyed by upper-case SKU (one query, for validating imported rows)."""
    return {r["sku"].upper(): dict(r) for r in conn.execute("SELECT id, sku, status FROM variant").fetchall()}


# ================================================================== inventory
# SQL for the stock ledger and physical stock counts. Ledger rows are append-only.

def insert_movement(conn, variant_id: int, movement_date: str, qty_change: int, kind: str, reason: str = "",
                    sales_transaction_id: int | None = None, purchase_line_id: int | None = None,
                    stock_count_id: int | None = None, submission_key: str | None = None) -> int:
    return conn.execute(
        "INSERT INTO stock_movement (variant_id, movement_date, qty_change, kind, reason, sales_transaction_id, "
        "purchase_line_id, stock_count_id, submission_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (variant_id, movement_date, qty_change, kind, reason, sales_transaction_id, purchase_line_id,
         stock_count_id, submission_key)).lastrowid


def get_movement(conn, movement_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM stock_movement WHERE id = ?", (movement_id,)).fetchone())


def find_movement_by_submission(conn, key: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM stock_movement WHERE submission_key = ?", (key,)).fetchone())


def current_stock(conn, variant_id: int) -> int:
    return conn.execute("SELECT COALESCE(SUM(qty_change), 0) FROM stock_movement WHERE variant_id = ?",
                        (variant_id,)).fetchone()[0]


def stock_as_of(conn, variant_id: int, on_date: str) -> int:
    return conn.execute(
        "SELECT COALESCE(SUM(qty_change), 0) FROM stock_movement WHERE variant_id = ? AND movement_date <= ?",
        (variant_id, on_date)).fetchone()[0]


def movement_count(conn, variant_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM stock_movement WHERE variant_id = ?", (variant_id,)).fetchone()[0]


def movements_for_variant(conn, variant_id: int) -> list[dict[str, Any]]:
    """Ledger with a running balance, oldest first."""
    return rows_to_dicts(conn.execute(
        "SELECT id, movement_date, kind, qty_change, reason, stock_count_id, purchase_line_id, sales_transaction_id, "
        "SUM(qty_change) OVER (ORDER BY movement_date, id) AS balance, created_at "
        "FROM stock_movement WHERE variant_id = ? ORDER BY movement_date, id", (variant_id,)).fetchall())


def insert_stock_count(conn, variant_id: int, count_date: str, counted_qty: int, system_qty: int,
                       reason: str, submission_key: str | None) -> int:
    return conn.execute(
        "INSERT INTO stock_count (variant_id, count_date, counted_qty, system_qty, reason, submission_key) "
        "VALUES (?, ?, ?, ?, ?, ?)", (variant_id, count_date, counted_qty, system_qty, reason, submission_key)).lastrowid


def get_stock_count(conn, count_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM stock_count WHERE id = ?", (count_id,)).fetchone())


def find_stock_count_by_submission(conn, key: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM stock_count WHERE submission_key = ?", (key,)).fetchone())


def latest_count_date(conn, variant_id: int) -> str | None:
    return conn.execute("SELECT MAX(count_date) FROM stock_count WHERE variant_id = ?", (variant_id,)).fetchone()[0]


def counts_for_variant(conn, variant_id: int) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT c.*, c.counted_qty - c.system_qty AS difference, m.id AS movement_id FROM stock_count c "
        "LEFT JOIN stock_movement m ON m.stock_count_id = c.id WHERE c.variant_id = ? ORDER BY c.count_date, c.id",
        (variant_id,)).fetchall())


def movement_for_count(conn, count_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM stock_movement WHERE stock_count_id = ?", (count_id,)).fetchone())


def sale_reduced_stock(conn, sales_transaction_id: int) -> bool:
    return conn.execute("SELECT EXISTS (SELECT 1 FROM stock_movement WHERE sales_transaction_id = ?)",
                        (sales_transaction_id,)).fetchone()[0] == 1


def all_movements(conn, kinds: tuple[str, ...] | None = None, date_from: str | None = None,
                  date_to: str | None = None) -> list[dict[str, Any]]:
    """Ledger rows of every item (newest first), optionally only some kinds / a date range (reports)."""
    where, params = [], []
    if kinds:
        where.append(f"m.kind IN ({', '.join('?' for _ in kinds)})"); params += list(kinds)
    if date_from:
        where.append("m.movement_date >= ?"); params.append(date_from)
    if date_to:
        where.append("m.movement_date <= ?"); params.append(date_to)
    return rows_to_dicts(conn.execute(
        "SELECT m.id, m.movement_date, m.kind, m.qty_change, m.reason, m.stock_count_id, m.created_at, "
        "v.sku, v.label, p.name AS product_name FROM stock_movement m JOIN variant v ON v.id = m.variant_id "
        "JOIN product p ON p.id = v.product_id " + ("WHERE " + " AND ".join(where) if where else "") +
        " ORDER BY m.movement_date DESC, m.id DESC", params).fetchall())


def all_counts(conn, date_from: str | None = None, date_to: str | None = None) -> list[dict[str, Any]]:
    where, params = [], []
    if date_from:
        where.append("c.count_date >= ?"); params.append(date_from)
    if date_to:
        where.append("c.count_date <= ?"); params.append(date_to)
    return rows_to_dicts(conn.execute(
        "SELECT c.id, c.count_date, c.counted_qty, c.system_qty, c.counted_qty - c.system_qty AS difference, "
        "c.reason, c.created_at, v.sku, v.label, p.name AS product_name FROM stock_count c "
        "JOIN variant v ON v.id = c.variant_id JOIN product p ON p.id = v.product_id "
        + ("WHERE " + " AND ".join(where) if where else "") + " ORDER BY c.count_date DESC, c.id DESC",
        params).fetchall())


# ================================================================== purchases
# SQL for purchases (actual recorded costs).

def insert_purchase(conn, supplier_id: int, order_date: str, notes: str, submission_key: str | None) -> int:
    return conn.execute("INSERT INTO purchase (supplier_id, order_date, notes, submission_key) VALUES (?, ?, ?, ?)",
                        (supplier_id, order_date, notes, submission_key)).lastrowid


def insert_purchase_line(conn, purchase_id: int, variant_id: int, quantity: int, actual_unit_cost_paise: int,
                         gst_rate_bp: int, recommendation_line_id: int | None = None) -> int:
    return conn.execute(
        "INSERT INTO purchase_line (purchase_id, variant_id, quantity, actual_unit_cost_paise, gst_rate_bp, "
        "recommendation_line_id) VALUES (?, ?, ?, ?, ?, ?)",
        (purchase_id, variant_id, quantity, actual_unit_cost_paise, gst_rate_bp, recommendation_line_id)).lastrowid


def get_purchase(conn, purchase_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute(
        "SELECT p.*, s.name AS supplier_name FROM purchase p JOIN supplier s ON s.id = p.supplier_id WHERE p.id = ?",
        (purchase_id,)).fetchone())


def find_purchase_by_submission(conn, key: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM purchase WHERE submission_key = ?", (key,)).fetchone())


def purchase_lines(conn, purchase_id: int) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT pl.*, v.sku, v.label, pr.name AS product_name FROM purchase_line pl "
        "JOIN variant v ON v.id = pl.variant_id JOIN product pr ON pr.id = v.product_id "
        "WHERE pl.purchase_id = ? ORDER BY pl.id", (purchase_id,)).fetchall())


def list_purchases(conn, status: str | None = None) -> list[dict[str, Any]]:
    sql = ("SELECT p.*, s.name AS supplier_name, COUNT(pl.id) AS line_count, "
           "COALESCE(SUM((pl.quantity * pl.actual_unit_cost_paise * (10000 + pl.gst_rate_bp) + 5000) / 10000), 0) "
           "AS total_incl_gst_paise "
           "FROM purchase p JOIN supplier s ON s.id = p.supplier_id LEFT JOIN purchase_line pl ON pl.purchase_id = p.id ")
    params: list[Any] = []
    if status:
        sql += "WHERE p.status = ? "
        params.append(status)
    return rows_to_dicts(conn.execute(sql + "GROUP BY p.id ORDER BY p.order_date DESC, p.id DESC", params).fetchall())


def set_purchase_status(conn, purchase_id: int, status: str, received_date: str | None, notes: str) -> None:
    conn.execute("UPDATE purchase SET status = ?, received_date = ?, notes = ? WHERE id = ?",
                 (status, received_date, notes, purchase_id))


def actual_cost_history(conn, variant_id: int) -> list[dict[str, Any]]:
    """What was actually paid, per purchase line (not the current price list)."""
    return rows_to_dicts(conn.execute(
        "SELECT p.id AS purchase_id, p.order_date, p.received_date, p.status, s.name AS supplier_name, "
        "pl.quantity, pl.actual_unit_cost_paise, pl.gst_rate_bp, "
        "(pl.actual_unit_cost_paise * (10000 + pl.gst_rate_bp) + 5000) / 10000 AS actual_unit_cost_incl_gst_paise "
        "FROM purchase_line pl JOIN purchase p ON p.id = pl.purchase_id JOIN supplier s ON s.id = p.supplier_id "
        "WHERE pl.variant_id = ? AND p.status <> 'CANCELLED' ORDER BY p.order_date DESC, p.id DESC",
        (variant_id,)).fetchall())


def all_purchase_lines(conn, date_from: str | None = None, date_to: str | None = None,
                       include_cancelled: bool = True) -> list[dict[str, Any]]:
    """Every purchase line with its order, supplier and item (newest first) — actual invoice costs."""
    where, params = [], []
    if date_from:
        where.append("p.order_date >= ?"); params.append(date_from)
    if date_to:
        where.append("p.order_date <= ?"); params.append(date_to)
    if not include_cancelled:
        where.append("p.status <> 'CANCELLED'")
    return rows_to_dicts(conn.execute(
        "SELECT p.id AS purchase_id, p.order_date, p.received_date, p.status, s.name AS supplier_name, "
        "pl.id AS line_id, pl.quantity, pl.actual_unit_cost_paise, pl.gst_rate_bp, v.sku, v.label, "
        "pr.name AS product_name FROM purchase_line pl JOIN purchase p ON p.id = pl.purchase_id "
        "JOIN supplier s ON s.id = p.supplier_id JOIN variant v ON v.id = pl.variant_id "
        "JOIN product pr ON pr.id = v.product_id " + ("WHERE " + " AND ".join(where) if where else "") +
        " ORDER BY p.order_date DESC, p.id DESC, pl.id", params).fetchall())


# ================================================================== sales
# SQL for sales: dated transactions, monthly totals, import batches, monthly series.

# ---------------------------------------------------------------- transactions
def insert_transaction(conn, variant_id: int, sale_date: str, quantity: int, unit_price_paise: int | None,
                       import_batch_id: int | None = None, source_row: int | None = None,
                       submission_key: str | None = None) -> int:
    return conn.execute(
        "INSERT INTO sales_transaction (variant_id, sale_date, quantity, unit_price_paise, import_batch_id, "
        "source_row, submission_key) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (variant_id, sale_date, quantity, unit_price_paise, import_batch_id, source_row, submission_key)).lastrowid


def get_transaction(conn, tx_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute(
        "SELECT t.*, v.sku FROM sales_transaction t JOIN variant v ON v.id = t.variant_id WHERE t.id = ?",
        (tx_id,)).fetchone())


def find_transaction_by_submission(conn, key: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM sales_transaction WHERE submission_key = ?", (key,)).fetchone())


def void_transaction(conn, tx_id: int, reason: str) -> None:
    conn.execute("UPDATE sales_transaction SET voided_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), void_reason = ? "
                 "WHERE id = ?", (reason, tx_id))


def active_transactions_in_month(conn, variant_id: int, month: str) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT * FROM sales_transaction WHERE variant_id = ? AND substr(sale_date, 1, 7) = ? AND voided_at IS NULL "
        "ORDER BY sale_date, id", (variant_id, month)).fetchall())


def count_identical_active(conn, variant_id: int, sale_date: str, quantity: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM sales_transaction WHERE variant_id = ? AND sale_date = ? AND quantity = ? "
        "AND voided_at IS NULL", (variant_id, sale_date, quantity)).fetchone()[0]


def list_transactions(conn, variant_id: int | None = None, month_from: str | None = None,
                      month_to: str | None = None, include_voided: bool = False) -> list[dict[str, Any]]:
    where, params = [], []
    if variant_id is not None:
        where.append("t.variant_id = ?"); params.append(variant_id)
    if month_from:
        where.append("substr(t.sale_date, 1, 7) >= ?"); params.append(month_from)
    if month_to:
        where.append("substr(t.sale_date, 1, 7) <= ?"); params.append(month_to)
    if not include_voided:
        where.append("t.voided_at IS NULL")
    sql = ("SELECT t.*, v.sku, v.label, p.name AS product_name, b.file_name AS import_file "
           "FROM sales_transaction t JOIN variant v ON v.id = t.variant_id JOIN product p ON p.id = v.product_id "
           "LEFT JOIN import_batch b ON b.id = t.import_batch_id "
           + ("WHERE " + " AND ".join(where) if where else "") + " ORDER BY t.sale_date, t.id")
    return rows_to_dicts(conn.execute(sql, params).fetchall())


# ---------------------------------------------------------------- monthly totals
def get_total(conn, variant_id: int, month: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM monthly_sales_total WHERE variant_id = ? AND month = ?",
                                    (variant_id, month)).fetchone())


def insert_total(conn, variant_id: int, month: str, quantity: int, import_batch_id: int | None = None,
                 source_row: int | None = None) -> int:
    return conn.execute(
        "INSERT INTO monthly_sales_total (variant_id, month, quantity, import_batch_id, source_row) VALUES (?, ?, ?, ?, ?)",
        (variant_id, month, quantity, import_batch_id, source_row)).lastrowid


def update_total(conn, total_id: int, quantity: int, import_batch_id: int | None, source_row: int | None) -> None:
    conn.execute("UPDATE monthly_sales_total SET quantity = ?, import_batch_id = ?, source_row = ?, "
                 "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
                 (quantity, import_batch_id, source_row, total_id))


def delete_total(conn, total_id: int) -> None:
    conn.execute("DELETE FROM monthly_sales_total WHERE id = ?", (total_id,))


def list_totals(conn, variant_id: int | None = None, month_from: str | None = None,
                month_to: str | None = None) -> list[dict[str, Any]]:
    where, params = [], []
    if variant_id is not None:
        where.append("m.variant_id = ?"); params.append(variant_id)
    if month_from:
        where.append("m.month >= ?"); params.append(month_from)
    if month_to:
        where.append("m.month <= ?"); params.append(month_to)
    sql = ("SELECT m.*, v.sku, v.label, p.name AS product_name, b.file_name AS import_file "
           "FROM monthly_sales_total m JOIN variant v ON v.id = m.variant_id JOIN product p ON p.id = v.product_id "
           "LEFT JOIN import_batch b ON b.id = m.import_batch_id "
           + ("WHERE " + " AND ".join(where) if where else "") + " ORDER BY m.month, v.sku")
    return rows_to_dicts(conn.execute(sql, params).fetchall())


# ---------------------------------------------------------------- monthly series (one source per month)
def monthly_series(conn, variant_id: int | None = None, month_from: str | None = None,
                   month_to: str | None = None) -> list[dict[str, Any]]:
    where, params = [], []
    if variant_id is not None:
        where.append("s.variant_id = ?"); params.append(variant_id)
    if month_from:
        where.append("s.month >= ?"); params.append(month_from)
    if month_to:
        where.append("s.month <= ?"); params.append(month_to)
    sql = ("SELECT s.variant_id, v.sku, v.label, p.name AS product_name, s.month, s.quantity, s.source, s.entry_count "
           "FROM v_monthly_sales s JOIN variant v ON v.id = s.variant_id JOIN product p ON p.id = v.product_id "
           + ("WHERE " + " AND ".join(where) if where else "") + " ORDER BY v.sku, s.month")
    return rows_to_dicts(conn.execute(sql, params).fetchall())


# ---------------------------------------------------------------- import batches
def find_batch(conn, file_sha256: str, kind: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM import_batch WHERE file_sha256 = ? AND kind = ?",
                                    (file_sha256, kind)).fetchone())


def insert_batch(conn, kind: str, file_name: str, file_sha256: str, rows_accepted: int, rows_rejected: int) -> int:
    return conn.execute(
        "INSERT INTO import_batch (kind, file_name, file_sha256, rows_accepted, rows_rejected) VALUES (?, ?, ?, ?, ?)",
        (kind, file_name, file_sha256, rows_accepted, rows_rejected)).lastrowid


def list_batches(conn) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute("SELECT * FROM import_batch ORDER BY id DESC").fetchall())
