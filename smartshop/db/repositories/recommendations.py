"""SQL for purchase planning inputs and saved recommendation plans."""

from __future__ import annotations

import json
from typing import Any

from smartshop.db.repositories._util import row_to_dict, rows_to_dicts


# ---------------------------------------------------------------- planning inputs
def variants_for_planning(conn) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT v.id, v.sku, v.label, v.status, v.safety_stock, v.storage_litres_per_unit, p.name AS product_name, "
        "COALESCE(s.stock_qty, 0) AS stock, COALESCE(o.on_order_qty, 0) AS on_order "
        "FROM variant v JOIN product p ON p.id = v.product_id "
        "LEFT JOIN v_variant_stock s ON s.variant_id = v.id LEFT JOIN v_on_order o ON o.variant_id = v.id "
        "ORDER BY v.sku").fetchall())


def last_actual_costs(conn) -> dict[tuple[int, int], dict[str, Any]]:
    """Most recent actually-paid price per (variant, supplier), ignoring cancelled orders."""
    rows = conn.execute(
        "SELECT pl.variant_id, p.supplier_id, pl.actual_unit_cost_paise, pl.gst_rate_bp, p.order_date, p.id AS purchase_id "
        "FROM purchase_line pl JOIN purchase p ON p.id = pl.purchase_id WHERE p.status <> 'CANCELLED' "
        "ORDER BY p.order_date, p.id").fetchall()
    return {(r["variant_id"], r["supplier_id"]): dict(r) for r in rows}     # later rows overwrite earlier


# ---------------------------------------------------------------- saving
def insert_run(conn, forecast_run_id: int, budget_paise: int, storage_free: float, review_months: int,
               algorithm_version: str, settings: dict, input_sha256: str, include_gst: bool, cost_basis: str,
               capacity: float, used_before: float, notes: list[str], note: str,
               submission_key: str | None = None) -> int:
    return conn.execute(
        "INSERT INTO recommendation_run (forecast_run_id, budget_paise, storage_free_litres, review_period_months, "
        "algorithm_version, settings_json, input_sha256, include_gst, cost_basis, storage_capacity_litres, "
        "storage_used_before, notes_json, note, submission_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (forecast_run_id, budget_paise, storage_free, review_months, algorithm_version,
         json.dumps(settings, sort_keys=True), input_sha256, int(include_gst), cost_basis, capacity, used_before,
         json.dumps(notes, ensure_ascii=False), note, submission_key)).lastrowid


def find_run_by_submission(conn, key: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT id FROM recommendation_run WHERE submission_key = ?", (key,)).fetchone())


def insert_line(conn, run_id: int, variant_id: int, offer_id: int | None, urgency: str, target: int, packs: int,
                pack_size: int | None, unit_price: int | None, gst_bp: int | None, basis: str | None,
                cost_source: str, min_order: int | None, litres_per_unit: float, priority: int, need: int,
                protect: int, packs_wanted: int, reason_code: str, explanation: str, inputs: dict) -> int:
    return conn.execute(
        "INSERT INTO recommendation_line (run_id, variant_id, supplier_offer_id, urgency, target_qty, recommended_packs, "
        "pack_size_snapshot, unit_cost_paise_snapshot, gst_rate_bp_snapshot, price_basis_snapshot, cost_source, "
        "min_order_packs_snapshot, storage_litres_per_unit_snapshot, priority, need_qty, protect_qty, packs_wanted, "
        "reason_code, explanation, inputs_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, variant_id, offer_id, urgency, target, packs, pack_size, unit_price, gst_bp, basis, cost_source,
         min_order, litres_per_unit, priority, need, protect, packs_wanted, reason_code, explanation,
         json.dumps(inputs, sort_keys=True, ensure_ascii=False))).lastrowid


# ---------------------------------------------------------------- reading
def get_run(conn, run_id: int) -> dict[str, Any] | None:
    row = row_to_dict(conn.execute("SELECT * FROM recommendation_run WHERE id = ?", (run_id,)).fetchone())
    if row:
        row["settings"] = json.loads(row["settings_json"])
        row["notes"] = json.loads(row["notes_json"])
    return row


def list_runs(conn) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute("SELECT * FROM recommendation_run ORDER BY id DESC").fetchall())


def plan_lines(conn, run_id: int) -> list[dict[str, Any]]:
    rows = rows_to_dicts(conn.execute(
        "SELECT r.*, v.sku, v.label, p.name AS product_name, l.inputs_json, l.pack_size_snapshot, "
        "l.min_order_packs_snapshot, l.unit_cost_paise_snapshot, l.gst_rate_bp_snapshot "
        "FROM v_recommendation_line r JOIN recommendation_line l ON l.id = r.line_id "
        "JOIN variant v ON v.id = r.variant_id JOIN product p ON p.id = v.product_id "
        "WHERE r.run_id = ? ORDER BY r.priority", (run_id,)).fetchall())
    for r in rows:
        r["inputs"] = json.loads(r.pop("inputs_json"))
        r["override_violations"] = json.loads(r["override_violations_json"]) if r["override_violations_json"] else []
    return rows


def get_line(conn, line_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute(
        "SELECT l.*, r.status AS run_status, v.sku FROM recommendation_line l JOIN recommendation_run r ON r.id = l.run_id "
        "JOIN variant v ON v.id = l.variant_id WHERE l.id = ?", (line_id,)).fetchone())


def get_override(conn, line_id: int) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM recommendation_override WHERE line_id = ?", (line_id,)).fetchone())


def upsert_override(conn, line_id: int, packs: int, reason: str, violations: list[str]) -> None:
    if get_override(conn, line_id):
        conn.execute("UPDATE recommendation_override SET override_packs = ?, reason = ?, violations_json = ?, "
                     "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE line_id = ?",
                     (packs, reason, json.dumps(violations, ensure_ascii=False), line_id))
    else:
        conn.execute("INSERT INTO recommendation_override (line_id, override_packs, reason, violations_json) "
                     "VALUES (?, ?, ?, ?)", (line_id, packs, reason, json.dumps(violations, ensure_ascii=False)))


def delete_override(conn, line_id: int) -> None:
    conn.execute("DELETE FROM recommendation_override WHERE line_id = ?", (line_id,))


def set_status(conn, run_id: int, status: str) -> None:
    conn.execute("UPDATE recommendation_run SET status = ? WHERE id = ?", (status, run_id))
