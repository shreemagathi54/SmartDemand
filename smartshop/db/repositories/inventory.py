"""SQL for the stock ledger and physical stock counts. Ledger rows are append-only."""

from __future__ import annotations

from typing import Any

from smartshop.db.repositories._util import row_to_dict, rows_to_dicts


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
