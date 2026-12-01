"""SQL for categories, products and variants."""

from __future__ import annotations

import sqlite3
from typing import Any

from smartshop.db.repositories._util import (count_where, like_pattern, row_to_dict, rows_to_dicts,
                                              update_columns)
from smartshop.db.repositories.suppliers import UNIT_CASH_SQL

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
