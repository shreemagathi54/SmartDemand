"""Dashboard summaries: stock-status rules by hand, read-only behaviour, trend split by source."""

from datetime import date

import pytest

from smartshop.services import dashboard_service as ds
from smartshop.services import forecast_service as fs
from smartshop.services import inventory_service as inv
from smartshop.services import recommendation_service as rs
from smartshop.services import sales_service as sales
from smartshop.services import settings_service as st
from tests.unit.services.conftest import count


def last_months(n, today=None):
    t = today or date.today()
    out = []
    for k in range(n, 0, -1):
        m = t.year * 12 + t.month - 1 - k
        out.append(f"{m // 12:04d}-{m % 12 + 1:02d}")
    return out


@pytest.mark.parametrize("stock,on_order,safety,fc,code", [
    (0, 50, 10, 30.0, ds.OUT_OF_STOCK),          # nothing on the shelf now, even with an order coming
    (5, 3, 10, 30.0, ds.BELOW_SAFETY),           # 5 + 3 = 8 < 10
    (20, 0, 10, None, ds.NO_FORECAST),           # safety met, demand unknown
    (20, 5, 10, 30.0, ds.SHORT_NEXT_MONTH),      # 25 < 30 + 10
    (40, 0, 10, 30.0, ds.OK),                    # 40 ≥ 30 + 10 (boundary is OK)
])
def test_stock_status_rules(stock, on_order, safety, fc, code):
    got, why = ds.stock_status(stock, on_order, safety, fc)
    assert got == code and why


def test_empty_shop_overview(conn):
    o = ds.overview(conn)
    assert o["stock"] == [] and o["forecast"] is None and o["plan"] is None and o["trend"] == []


@pytest.fixture
def busy(conn, shop):
    for m in last_months(12):
        sales.set_monthly_total(conn, shop["blue"], m, 60)
    m1, m2 = last_months(2)
    sales.add_transaction(conn, shop["black"], f"{m1}-05", 4, reduce_stock=False)
    sales.add_transaction(conn, shop["black"], f"{m2}-07", 6, reduce_stock=False)
    inv.record_opening_stock(conn, shop["blue"], 70, "2020-01-01")
    inv.record_opening_stock(conn, shop["black"], 3, "2020-01-01")
    st.update_settings(conn, storage_capacity_litres=100, default_budget_paise=1_000_000)
    return shop


def test_overview_classifies_items_and_reports_runs(conn, busy):
    o = ds.overview(conn)
    by = {r["sku"]: r for r in o["stock"]}
    assert by["GP-BLK-05"]["status"] == ds.BELOW_SAFETY            # 3 < safety 20
    assert by["GP-BLU-05"]["status"] == ds.NO_FORECAST             # 70 ≥ 20, no forecast yet
    assert o["forecast"] is None and o["attention"] == [by["GP-BLK-05"]]
    fs.run_forecast(conn)
    o = ds.overview(conn)
    by = {r["sku"]: r for r in o["stock"]}
    # blue: forecast 60 next month; 70 < 60 + 20 → may run short
    assert by["GP-BLU-05"]["next_forecast"] == pytest.approx(60) and by["GP-BLU-05"]["status"] == ds.SHORT_NEXT_MONTH
    assert o["forecast"]["tested"] + o["forecast"]["untested"] + o["forecast"]["no_data"] == 2
    assert [r["status"] for r in o["stock"]] == sorted((r["status"] for r in o["stock"]), key=ds.STATUS_ORDER.index)
    assert o["plan"] is None
    rs.create_plan(conn)
    plan = ds.overview(conn)["plan"]
    assert plan["status"] == "DRAFT" and not plan["stale"] and plan["buying"] >= 1
    fs.run_forecast(conn)                                          # newer forecast → plan is now stale
    tables = ("sales_transaction", "monthly_sales_total", "stock_movement", "audit_log", "forecast_run",
              "recommendation_run", "recommendation_override")
    before = {t: count(conn, t) for t in tables}
    assert ds.overview(conn)["plan"]["stale"]
    ds.item_history_and_forecast(conn, busy["blue"], fs.latest_run_id(conn))
    assert {t: count(conn, t) for t in tables} == before, "dashboard reads must not change shop records"


def test_sales_trend_keeps_sources_apart(conn, busy):
    trend = ds.sales_trend(conn)
    m1, m2 = last_months(2)
    rows = {(r["month"], r["source"]): r["quantity"] for r in trend}
    assert rows[(m1, sales.MONTHLY_TOTAL)] == 60 and rows[(m1, sales.TRANSACTIONS)] == 4
    assert rows[(m2, sales.TRANSACTIONS)] == 6
    assert sum(r["quantity"] for r in trend) == 12 * 60 + 10       # nothing double-counted


def test_item_history_and_forecast(conn, busy):
    data = ds.item_history_and_forecast(conn, busy["blue"], None)
    assert len(data["history"]) == 12 and data["forecast"] == []
    res = fs.run_forecast(conn)
    data = ds.item_history_and_forecast(conn, busy["blue"], res.run_id)
    assert len(data["forecast"]) == 3 and all(f["quantity"] == pytest.approx(60) for f in data["forecast"])


def test_outdated_forecast_is_detected(conn, busy):
    fs.run_forecast(conn)
    later = date(date.today().year + 1, 1, 15)
    assert ds.overview(conn, today=later)["forecast_outdated"]
    assert not ds.overview(conn)["forecast_outdated"]
