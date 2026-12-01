"""SQL for suppliers and supplier offers (the current price list = estimated costs)."""

from __future__ import annotations

from typing import Any

from smartshop.db.repositories._util import count_where, row_to_dict, rows_to_dicts, update_columns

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
