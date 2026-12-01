"""Forecast runs: eligibility, saved metadata, immutability, reproducibility, sales untouched."""

import json
import sqlite3
from datetime import date

import pytest

from smartshop.core.errors import NotFoundError, ValidationError
from smartshop.forecasting import ALGORITHM_VERSION
from smartshop.services import catalogue_service as cat
from smartshop.services import forecast_service as fs
from smartshop.services import sales_service as sales
from tests.unit.services.conftest import count

TODAY = date(2026, 10, 12)
NOTEBOOK = [52, 48, 55, 60, 58, 63, 61, 95, 70, 66, 64, 69]           # Oct 2025 .. Sep 2026


@pytest.fixture
def history(conn, shop):
    months = [f"2025-{m}" for m in ("10", "11", "12")] + [f"2026-{m:02d}" for m in range(1, 10)]
    for m, q in zip(months, NOTEBOOK):
        sales.set_monthly_total(conn, shop["blue"], m, q, today=TODAY)
    for d, q in [("2026-08-04", 3), ("2026-09-10", 2)]:                       # black: 2 months only
        sales.add_transaction(conn, shop["black"], d, q, today=TODAY)
    return shop


def snapshot_sales(conn):
    return (conn.execute("SELECT * FROM monthly_sales_total ORDER BY id").fetchall(),
            conn.execute("SELECT * FROM sales_transaction ORDER BY id").fetchall())


def test_run_forecast_saves_metadata_and_results(conn, history):
    before = [list(map(tuple, t)) for t in snapshot_sales(conn)]
    res = fs.run_forecast(conn, today=TODAY, note="October planning")
    assert (res.as_of_month, res.variants, res.tested, res.untested, res.no_data) == ("2026-10", 2, 1, 1, 0)
    run = fs.get_run(conn, res.run_id)
    assert run["algorithm_version"] == ALGORITHM_VERSION and len(run["input_sha256"]) == 64
    assert run["settings"]["horizon"] == 3 and run["settings"]["tie_tolerance"] == 0.05
    assert run["created_at"].endswith("Z") and run["note"] == "October planning"
    summary = {r["sku"]: r for r in fs.run_summary(conn, res.run_id)}
    blue, black = summary["GP-BLU-05"], summary["GP-BLK-05"]
    assert (blue["status"], blue["method"], blue["selection_mode"]) == ("TESTED", "MA3", "AUTO")
    assert [f["forecast_qty"] for f in blue["forecasts"]] == pytest.approx([66.3333] * 3)
    assert blue["forecasts"][0]["range_low"] is not None and blue["mae"] > 0
    assert (black["status"], black["method"], black["selection_mode"]) == ("UNTESTED", "MEAN", "RULE")
    assert black["forecasts"][0]["range_low"] is None and black["mae"] is None
    assert [list(map(tuple, t)) for t in snapshot_sales(conn)] == before        # sales untouched
    assert conn.execute("SELECT action FROM audit_log WHERE entity = 'forecast_run'").fetchone()[0] == "FORECAST"


def test_input_snapshot_records_origin_and_source(conn, history):
    res = fs.run_forecast(conn, today=TODAY)
    d = fs.variant_detail(conn, res.run_id, history["black"])
    assert [(r["month"], r["quantity"], r["origin"], r["source"]) for r in d["inputs"]] == [
        ("2026-08", 3.0, "RECORDED", "TRANSACTIONS"), ("2026-09", 2.0, "RECORDED", "TRANSACTIONS")]
    blue = fs.variant_detail(conn, res.run_id, history["blue"])
    assert len(blue["inputs"]) == 12 and len(blue["evaluations"]) == 5
    assert sum(e["is_chosen"] for e in blue["evaluations"]) == 1


def test_discontinued_excluded_paused_flagged(conn, history):
    cat.set_variant_status(conn, history["black"], "DISCONTINUED", "dropped")
    assert fs.run_forecast(conn, today=TODAY).variants == 1
    cat.set_variant_status(conn, history["black"], "PAUSED", "back but paused")
    res = fs.run_forecast(conn, today=TODAY)
    black = next(r for r in fs.run_summary(conn, res.run_id) if r["sku"] == "GP-BLK-05")
    assert "ITEM_PAUSED" in [f["code"] for f in black["flags"]]


def test_variant_with_no_sales_saved_as_no_data(conn, shop):
    res = fs.run_forecast(conn, today=TODAY)
    assert res.no_data == 2
    row = fs.run_summary(conn, res.run_id)[0]
    assert row["status"] == "NO_DATA" and row["forecasts"] == [] and row["method"] is None


def test_manual_override_stored(conn, history):
    res = fs.run_forecast(conn, today=TODAY, manual_methods={history["blue"]: ("TREND", "exam season growth")})
    blue = next(r for r in fs.run_summary(conn, res.run_id) if r["sku"] == "GP-BLU-05")
    assert (blue["method"], blue["selection_mode"]) == ("TREND", "MANUAL")
    assert "exam season growth" in blue["reason"] and "automatic rule would choose MA3" in blue["reason"]


@pytest.mark.parametrize("manual, msg", [("NEWTON", "unknown method"), ("TREND", "needs at least 4")])
def test_invalid_manual_choices(conn, history, manual, msg):
    target = history["blue"] if manual == "NEWTON" else history["black"]
    with pytest.raises(ValidationError, match=msg):
        fs.run_forecast(conn, today=TODAY, manual_methods={target: (manual, "")})
    assert count(conn, "forecast_run") == 0                      # nothing half-saved


def test_runs_are_never_overwritten_and_immutable(conn, history):
    r1 = fs.run_forecast(conn, today=TODAY)
    sales.set_monthly_total(conn, history["blue"], "2026-09", 120, today=TODAY)     # correction later
    r2 = fs.run_forecast(conn, today=TODAY)
    f1 = fs.run_summary(conn, r1.run_id)[1]["forecasts"][0]["forecast_qty"]
    f2 = fs.run_summary(conn, r2.run_id)[1]["forecasts"][0]["forecast_qty"]
    assert f1 == pytest.approx(66.3333) and f2 == pytest.approx((66 + 64 + 120) / 3, abs=1e-3)
    assert fs.get_run(conn, r1.run_id)["input_sha256"] != fs.get_run(conn, r2.run_id)["input_sha256"]
    assert [r["id"] for r in fs.list_runs(conn)] == [r2.run_id, r1.run_id]
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute("UPDATE forecast_result SET forecast_qty = 1 WHERE run_id = ?", (r1.run_id,))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute("UPDATE forecast_run SET note = 'x' WHERE id = ?", (r1.run_id,))


def test_saved_run_reproduces_exactly_from_its_snapshot(conn, history):
    res = fs.run_forecast(conn, today=TODAY, manual_methods={history["blue"]: ("SES", "test")})
    sales.set_monthly_total(conn, history["blue"], "2026-09", 500, today=TODAY)     # later change must not matter
    for vid in (history["blue"], history["black"]):
        check = fs.reproduce(conn, res.run_id, vid)
        assert check["matches"], check


def test_same_data_same_fingerprint_and_results(conn, history):
    a, b = fs.run_forecast(conn, today=TODAY), fs.run_forecast(conn, today=TODAY)
    assert fs.get_run(conn, a.run_id)["input_sha256"] == fs.get_run(conn, b.run_id)["input_sha256"]
    strip = lambda rows: [(r["sku"], r["method"], r["forecasts"]) for r in rows]  # noqa: E731
    assert strip(fs.run_summary(conn, a.run_id)) == strip(fs.run_summary(conn, b.run_id))


def test_as_of_month_validation(conn, history):
    with pytest.raises(ValidationError, match="later than the current month"):
        fs.run_forecast(conn, as_of_month="2026-11", today=TODAY)
    res = fs.run_forecast(conn, as_of_month="2026-06", today=TODAY)          # back-dated "what if" run
    blue = next(r for r in fs.run_summary(conn, res.run_id) if r["sku"] == "GP-BLU-05")
    assert blue["forecasts"][0]["target_month"] == "2026-06" and blue["months_used"] == 8


def test_unknown_run_or_variant(conn, history):
    with pytest.raises(NotFoundError):
        fs.get_run(conn, 999)
    res = fs.run_forecast(conn, today=TODAY)
    with pytest.raises(NotFoundError):
        fs.variant_detail(conn, res.run_id, 999)


def test_flags_are_valid_json_in_database(conn, history):
    res = fs.run_forecast(conn, today=TODAY)
    for (flags,) in conn.execute("SELECT flags_json FROM forecast_variant WHERE run_id = ?", (res.run_id,)):
        assert all({"code", "severity", "message"} <= set(f) for f in json.loads(flags))
