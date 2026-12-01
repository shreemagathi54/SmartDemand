"""Sample DEMO shop: only into an empty DEMO database, deterministic, exercises the warning paths."""

from datetime import date

import pytest

from smartshop.config import DataMode
from smartshop.db.connection import connect
from smartshop.db.database import create_database
from smartshop.demo.sample_shop import ITEMS, SampleDataRefused, load_sample_shop
from smartshop.services import dashboard_service as ds
from smartshop.services import recommendation_service as rs

TODAY = date(2026, 10, 12)
TABLES = ("variant", "supplier", "supplier_offer", "sales_transaction", "monthly_sales_total", "stock_movement",
          "purchase", "forecast_result", "recommendation_line")


def _db(paths, mode, name="shop.db"):
    return connect(create_database(paths.db_path(mode).with_name(name), mode, paths))


def _snapshot(conn):
    out = {}
    for t in TABLES:
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})") if r[1] not in ("created_at", "updated_at", "input_sha256")]
        out[t] = sorted(tuple(r) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {t}").fetchall())
    return out


def test_refused_for_real_and_for_non_empty(paths):
    real = _db(paths, DataMode.REAL)
    with pytest.raises(SampleDataRefused, match="never the real shop"):
        load_sample_shop(real, TODAY)
    assert real.execute("SELECT COUNT(*) FROM variant").fetchone()[0] == 0
    demo = _db(paths, DataMode.DEMO)
    load_sample_shop(demo, TODAY, with_forecast_and_plan=False)
    with pytest.raises(SampleDataRefused, match="already has records"):
        load_sample_shop(demo, TODAY)


def test_deterministic(paths):
    a, b = _db(paths, DataMode.DEMO, "a.db"), _db(paths, DataMode.DEMO, "b.db")
    load_sample_shop(a, TODAY)
    load_sample_shop(b, TODAY)
    assert _snapshot(a) == _snapshot(b)


def test_sample_shows_the_interesting_cases(paths):
    conn = _db(paths, DataMode.DEMO)
    created = load_sample_shop(conn, TODAY)
    assert created["items"] == len(ITEMS) and created["dated_sales"] > 0 and created["monthly_totals"] > 0
    o = ds.overview(conn, today=TODAY)
    by = {r["sku"]: r for r in o["stock"]}
    assert by["BP-BLU-07"]["status"] == ds.OUT_OF_STOCK
    assert "GL-40" not in by                                        # paused items are not stock-checked
    codes = {f["code"] for f in o["forecast"]["flags"]}
    assert {"INSUFFICIENT_HISTORY", "INTERMITTENT"} <= codes
    plan = rs.get_plan(conn, created["plan"])
    reasons = {ln["sku"]: ln["reason_code"] for ln in plan["lines"]}
    assert reasons["CR-24"] == "NO_SUPPLIER" and plan["effective_violations"] == []
    assert by["NB-100-UR"]["on_order"] == 24
