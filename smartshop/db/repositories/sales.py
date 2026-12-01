"""SQL for sales: dated transactions, monthly totals, import batches, monthly series."""

from __future__ import annotations

from typing import Any

from smartshop.db.repositories._util import row_to_dict, rows_to_dicts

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
