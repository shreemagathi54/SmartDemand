"""SQL for purchases (actual recorded costs)."""

from __future__ import annotations

from typing import Any

from smartshop.db.repositories._util import row_to_dict, rows_to_dicts, update_columns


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
