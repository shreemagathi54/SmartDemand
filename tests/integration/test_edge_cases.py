"""Phase 10 edge cases (ACCEPTANCE_CRITERIA P10): empty database, one product, one month, all-zero sales,
huge quantities, Tamil names. All on isolated TEST databases with synthetic records."""

from __future__ import annotations

from datetime import date

import pytest

from smartshop.core.errors import ValidationError
from smartshop.reporting import render
from smartshop.services import catalogue_service as cat
from smartshop.services import dashboard_service as ds
from smartshop.services import forecast_service as fs
from smartshop.services import recommendation_service as rs
from smartshop.services import report_service as rp
from smartshop.services import sales_service as sales
from smartshop.services import settings_service as st
from smartshop.services import supplier_service as sup


def _months(n: int) -> list[str]:
    t = date.today()
    return [f"{(t.year * 12 + t.month - 1 - k) // 12:04d}-{(t.year * 12 + t.month - 1 - k) % 12 + 1:02d}"
            for k in range(n, 0, -1)]


def test_empty_database_every_read_path(conn):
    run = fs.run_forecast(conn)
    assert fs.run_summary(conn, run.run_id) == []
    plan = rs.get_plan(conn, rs.create_plan(conn).run_id)
    assert plan["lines"] == [] and plan["totals"]["effective_budget_paise"] == 0
    assert sum(ds.overview(conn)["counts"].values()) == 0
    for key in ("shop_overview", "sales_summary", "adjustments", "purchase_costs"):
        report = rp.build(conn, key, "TEST")
        assert render.to_xlsx(report)[:2] == b"PK"
        assert all(s.rows == [] or key == "shop_overview" for s in report.sections)


def test_one_product_one_month_tamil_names(conn):
    cid = cat.create_category(conn, "நோட்டுகள்")
    pid = cat.create_product(conn, cid, "ரூல்டு நோட்டு")
    vid = cat.create_variant(conn, pid, "NB-TA-1", "172 பக்கம்", 0.4, safety_stock=5)
    sales.set_monthly_total(conn, vid, _months(1)[0], 30)
    run = fs.run_forecast(conn).run_id
    d = fs.variant_detail(conn, run, vid)
    assert d["status"] == "UNTESTED", "one month cannot be tested, and the app must say so"
    assert all(e.get("mae") is None for e in d["evaluations"]), "no error figure is invented for an untested method"
    assert [f["forecast_qty"] for f in d["forecasts"]] == [30, 30, 30]
    plan = rs.get_plan(conn, rs.create_plan(conn).run_id)
    assert plan["lines"][0]["reason_code"] == "NO_SUPPLIER" and plan["lines"][0]["effective_qty"] == 0
    assert [v["sku"] for v in cat.search_variants(conn, "ரூல்டு")] == ["NB-TA-1"]
    report = rp.build(conn, "shop_overview", "TEST")
    assert any("ரூல்டு நோட்டு" in str(cell) for s in report.sections for r in s.rows for cell in r)
    assert render.to_xlsx(report)[:2] == b"PK"
    section = next(s for s in report.sections if any("ரூல்டு நோட்டு" in str(c) for r in s.rows for c in r))
    assert "ரூல்டு நோட்டு" in render.to_csv(section).decode("utf-8-sig"), "Tamil text survives the CSV export"


def test_all_zero_sales(conn):
    pid = cat.create_product(conn, cat.create_category(conn, "Pens"), "Pen")
    vid = cat.create_variant(conn, pid, "P-0", "x", 0.01, safety_stock=3)
    for m in _months(12):
        sales.set_monthly_total(conn, vid, m, 0)
    sid = sup.create_supplier(conn, "S")
    sup.add_offer(conn, vid, sid, 500, 1800, pack_size=10)
    st.update_settings(conn, storage_capacity_litres=10, default_budget_paise=100_000)
    run = fs.run_forecast(conn).run_id
    d = fs.variant_detail(conn, run, vid)
    assert "ALL_ZERO" in [f["code"] for f in d["flags"]]
    assert all(f["forecast_qty"] == 0 for f in d["forecasts"])
    line = rs.get_plan(conn, rs.create_plan(conn).run_id)["lines"][0]
    assert line["effective_qty"] == 10, "only the safety stock (3) is bought, rounded up to one pack of 10"


def test_huge_quantities_stay_exact(conn):
    pid = cat.create_product(conn, cat.create_category(conn, "Bulk"), "Paper")
    vid = cat.create_variant(conn, pid, "BIG", "x", 0.001)
    for m in _months(12):
        sales.set_monthly_total(conn, vid, m, 1_000_000)
    sid = sup.create_supplier(conn, "S")
    sup.add_offer(conn, vid, sid, 99_99_999, 2800, pack_size=1000)
    st.update_settings(conn, storage_capacity_litres=1_000_000, default_budget_paise=10**12)
    run = fs.run_forecast(conn).run_id
    assert [f["forecast_qty"] for f in fs.variant_detail(conn, run, vid)["forecasts"]] == [1_000_000] * 3
    plan = rs.get_plan(conn, rs.create_plan(conn).run_id)
    ln = plan["lines"][0]
    excl = ln["effective_qty"] * 99_99_999
    assert ln["effective_excl_paise"] == excl                         # integer paise, no float drift
    assert ln["effective_gst_paise"] == (2 * excl * 2800 + 10000) // 20000
    assert plan["effective_violations"] == []
    budget = {r[0]: r[2] for r in rp.build(conn, "plan", "TEST", run_id=plan["id"]).section("Budget and storage").rows}
    assert budget["Cash to pay incl. GST (₹)"] * 100 == ln["effective_cash_paise"]
    today = date.today().replace(day=1).isoformat()          # current month: no monthly total there
    sales.add_transaction(conn, vid, today, 1_000_000)                # the largest allowed single sale
    with pytest.raises(ValidationError):
        sales.add_transaction(conn, vid, today, 1_000_001)
