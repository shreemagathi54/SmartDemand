"""SQL for forecast runs (immutable once written)."""

from __future__ import annotations

import json
from typing import Any

from smartshop.db.repositories._util import row_to_dict, rows_to_dicts


def variants_for_forecasting(conn, variant_ids: list[int] | None = None) -> list[dict[str, Any]]:
    """Every variant that is not discontinued (optionally a subset)."""
    sql = ("SELECT v.id, v.sku, v.label, v.status, p.name AS product_name FROM variant v "
           "JOIN product p ON p.id = v.product_id WHERE v.status <> 'DISCONTINUED'")
    params: list[Any] = []
    if variant_ids:
        sql += f" AND v.id IN ({', '.join('?' for _ in variant_ids)})"
        params += list(variant_ids)
    return rows_to_dicts(conn.execute(sql + " ORDER BY v.sku", params).fetchall())


def insert_run(conn, as_of_month: str, horizon: int, history: int, algorithm_version: str, settings: dict,
               input_sha256: str, variant_count: int, note: str, submission_key: str | None = None) -> int:
    return conn.execute(
        "INSERT INTO forecast_run (as_of_month, horizon_months, history_months, algorithm_version, settings_json, "
        "input_sha256, variant_count, note, submission_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (as_of_month, horizon, history, algorithm_version, json.dumps(settings, sort_keys=True), input_sha256,
         variant_count, note, submission_key)).lastrowid


def find_run_by_submission(conn, key: str) -> dict[str, Any] | None:
    return row_to_dict(conn.execute("SELECT * FROM forecast_run WHERE submission_key = ?", (key,)).fetchone())


def status_counts(conn, run_id: int) -> dict[str, int]:
    return {r[0]: r[1] for r in conn.execute(
        "SELECT status, COUNT(*) FROM forecast_variant WHERE run_id = ? GROUP BY status", (run_id,))}


def insert_variant(conn, run_id: int, variant_id: int, status: str, months_used: int, selection_mode: str | None,
                   flags: list[dict], details: dict, range_note: str, explanation: str) -> None:
    conn.execute(
        "INSERT INTO forecast_variant (run_id, variant_id, status, months_used, selection_mode, flags_json, "
        "method_details_json, range_note, explanation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, variant_id, status, months_used, selection_mode, json.dumps(flags, ensure_ascii=False),
         json.dumps(details, sort_keys=True), range_note, explanation))


def insert_inputs(conn, run_id: int, variant_id: int, rows: list[tuple[str, float, str, str]]) -> None:
    conn.executemany("INSERT INTO forecast_input (run_id, variant_id, month, quantity, origin, source) "
                     "VALUES (?, ?, ?, ?, ?, ?)", [(run_id, variant_id, *r) for r in rows])


def insert_evaluation(conn, run_id: int, variant_id: int, method: str, mae, rmse, wape, bias, n_folds: int,
                      n_errors: int, skill, is_chosen: bool, reason: str) -> None:
    conn.execute(
        "INSERT INTO forecast_evaluation (run_id, variant_id, method, mae, rmse, wape, bias, n_folds, n_errors, "
        "skill_vs_naive, is_chosen, reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, variant_id, method, mae, rmse, wape, bias, n_folds, n_errors, skill, int(is_chosen), reason))


def insert_result(conn, run_id: int, variant_id: int, month: str, qty: float, low: float | None,
                  high: float | None) -> None:
    conn.execute("INSERT INTO forecast_result (run_id, variant_id, target_month, forecast_qty, range_low, range_high) "
                 "VALUES (?, ?, ?, ?, ?, ?)", (run_id, variant_id, month, qty, low, high))


def get_run(conn, run_id: int) -> dict[str, Any] | None:
    row = row_to_dict(conn.execute("SELECT * FROM forecast_run WHERE id = ?", (run_id,)).fetchone())
    if row:
        row["settings"] = json.loads(row["settings_json"])
    return row


def list_runs(conn) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute("SELECT * FROM forecast_run ORDER BY id DESC").fetchall())


def run_summary(conn, run_id: int) -> list[dict[str, Any]]:
    rows = rows_to_dicts(conn.execute(
        "SELECT fv.*, v.sku, v.label, v.status AS variant_status, p.name AS product_name, "
        "e.method, e.mae, e.rmse, e.wape, e.bias, e.n_errors, e.skill_vs_naive, e.reason "
        "FROM forecast_variant fv JOIN variant v ON v.id = fv.variant_id JOIN product p ON p.id = v.product_id "
        "LEFT JOIN forecast_evaluation e ON e.run_id = fv.run_id AND e.variant_id = fv.variant_id AND e.is_chosen = 1 "
        "WHERE fv.run_id = ? ORDER BY v.sku", (run_id,)).fetchall())
    for r in rows:
        r["flags"] = json.loads(r["flags_json"])
        r["forecasts"] = results(conn, run_id, r["variant_id"])
    return rows


def results(conn, run_id: int, variant_id: int) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT target_month, forecast_qty, range_low, range_high FROM forecast_result WHERE run_id = ? AND variant_id = ? "
        "ORDER BY target_month", (run_id, variant_id)).fetchall())


def evaluations(conn, run_id: int, variant_id: int) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT * FROM forecast_evaluation WHERE run_id = ? AND variant_id = ? ORDER BY mae IS NULL, mae, method",
        (run_id, variant_id)).fetchall())


def inputs(conn, run_id: int, variant_id: int) -> list[dict[str, Any]]:
    return rows_to_dicts(conn.execute(
        "SELECT month, quantity, origin, source FROM forecast_input WHERE run_id = ? AND variant_id = ? ORDER BY month",
        (run_id, variant_id)).fetchall())


def variant_row(conn, run_id: int, variant_id: int) -> dict[str, Any] | None:
    row = row_to_dict(conn.execute("SELECT * FROM forecast_variant WHERE run_id = ? AND variant_id = ?",
                                   (run_id, variant_id)).fetchone())
    if row:
        row["flags"] = json.loads(row["flags_json"])
        row["method_details"] = json.loads(row["method_details_json"])
    return row
