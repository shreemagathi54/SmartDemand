"""Phase 10 end-to-end workflow (ACCEPTANCE_CRITERIA P10):

demo build -> export -> import into a separate REAL database -> forecast -> recommend -> override ->
finalise -> purchase -> receive -> reports -> backup -> change -> restore.

Everything runs in the per-test temporary data folder (conftest), with synthetic sample records only.
Each step checks its result against an independent source instead of trusting the step's own output.
"""

from __future__ import annotations

import csv
import io

import pytest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database, open_database
from smartshop.demo.sample_shop import load_sample_shop
from smartshop.reporting import render
from smartshop.reporting.model import rupees
from smartshop.services import backup_service as bk
from smartshop.services import catalogue_service as cat
from smartshop.services import forecast_service as fs
from smartshop.services import import_service as imp
from smartshop.services import inventory_service as inv
from smartshop.services import purchase_service as pur
from smartshop.services import recommendation_service as rs
from smartshop.services import report_service as rp
from smartshop.services import sales_export
from smartshop.services import settings_service as st
from smartshop.services import supplier_service as sup


def _series(conn) -> dict[tuple[str, str], int]:
    return {(r["sku"], r["month"]): r["quantity"] for r in sales_export.sales.monthly_series(conn)}


def _copy_catalogue(demo, real) -> None:
    """Re-create the DEMO shop's catalogue, suppliers and stock in REAL through the normal services."""
    s = st.get_settings(demo)
    st.update_settings(real, shop_name="E2E synthetic shop", storage_capacity_litres=s["storage_capacity_litres"],
                       default_budget_paise=s["default_budget_paise"], review_period_months=s["review_period_months"])
    supplier_ids = {x["id"]: sup.create_supplier(real, x["name"]) for x in sup.list_suppliers(demo)}
    categories, products = {}, {}
    for v in cat.search_variants(demo):
        if v["category_name"] not in categories:
            categories[v["category_name"]] = cat.create_category(real, v["category_name"])
        if v["product_name"] not in products:
            products[v["product_name"]] = cat.create_product(real, categories[v["category_name"]], v["product_name"])
        vid = cat.create_variant(real, products[v["product_name"]], v["sku"], v["label"], v["storage_litres_per_unit"],
                                 safety_stock=v["safety_stock"], status=v["status"],
                                 opening_stock=inv.current_stock(demo, v["id"]))
        for o in sup.offers_for_variant(demo, v["id"]):
            sup.add_offer(real, vid, supplier_ids[o["supplier_id"]], o["unit_cost_paise"], o["gst_rate_bp"],
                          pack_size=o["pack_size"], min_order_packs=o["min_order_packs"],
                          lead_time_days=o["lead_time_days"], is_available=bool(o["is_available"]),
                          is_preferred=bool(o["is_preferred"]), price_includes_gst=bool(o["price_includes_gst"]))
    for x in sup.list_suppliers(demo):
        if not x["is_active"]:
            sup.set_supplier_active(real, supplier_ids[x["id"]], False, "as in the demo shop")


def test_full_workflow_demo_to_real_and_back(tmp_path):
    paths = AppPaths.from_env()
    paths.ensure_dirs()

    # 1. Demo build ------------------------------------------------------------------------------
    demo_db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    with open_connection(demo_db) as demo:
        load_sample_shop(demo)
        demo_series = _series(demo)
        demo_run = fs.get_run(demo, fs.latest_run_id(demo))
        demo_forecasts = {r["sku"]: [f["forecast_qty"] for f in r["forecasts"]]
                          for r in fs.run_summary(demo, demo_run["id"])}
        _, series_csv = sales_export.export_monthly_series(demo, "csv")

        # 2. A separate REAL database, filled only through the services ------------------------------
        real_db = create_database(paths.db_path(DataMode.REAL), DataMode.REAL, paths)
        with open_database(real_db, DataMode.REAL, paths) as real:
            _copy_catalogue(demo, real)
    assert len(demo_series) > 50

    with open_database(real_db, DataMode.REAL, paths) as real:
        # 3. Import the exported history as monthly totals ------------------------------------------
        pv = imp.preview_import(real, imp.MT, "monthly_sales_series.csv", series_csv)
        assert pv.can_commit and not pv.errors, [i.message for i in pv.errors][:5]
        res = imp.commit_import(real, imp.MT, "monthly_sales_series.csv", series_csv, accept_warnings=True)
        assert res.inserted == len(demo_series) and res.replaced == 0
        assert _series(real) == demo_series, "REAL history equals the DEMO history it was exported from"
        again = imp.preview_import(real, imp.MT, "again.csv", series_csv)
        assert not again.can_commit and any("already" in i.message.lower() for i in again.errors), \
            [i.message for i in again.errors]
        with pytest.raises(imp.ImportBlockedError):
            imp.commit_import(real, imp.MT, "again.csv", series_csv, accept_warnings=True)
        assert _series(real) == demo_series, "a refused re-import changes nothing"

        # 4. Forecast: same history + same month => same forecasts as the demo shop ------------------
        run = fs.run_forecast(real, as_of_month=demo_run["as_of_month"])
        real_forecasts = {r["sku"]: [f["forecast_qty"] for f in r["forecasts"]] for r in fs.run_summary(real, run.run_id)}
        assert real_forecasts == demo_forecasts

        # 5. Recommend -------------------------------------------------------------------------------
        plan_id = rs.create_plan(real, rs.PlanOptions(forecast_run_id=run.run_id)).run_id
        plan = rs.get_plan(real, plan_id)
        assert plan["effective_violations"] == []
        assert plan["totals"]["original_budget_paise"] <= plan["budget_paise"]
        buying = [ln for ln in plan["lines"] if ln["original_packs"] > 0]
        assert buying, "the sample shop needs at least one purchase"

        # 6. Override one line (reduce to zero is always within limits) and finalise -----------------
        target = buying[0]
        assert rs.set_override(real, target["line_id"], 0, "E2E: already bought elsewhere") == []
        plan = rs.get_plan(real, plan_id)
        ov = next(ln for ln in plan["lines"] if ln["line_id"] == target["line_id"])
        assert ov["effective_packs"] == 0 and ov["original_packs"] == target["original_packs"], "original is kept"
        rs.finalise(real, plan_id)
        with pytest.raises(Exception, match="(?i)draft|finalised"):
            rs.set_override(real, target["line_id"], 1, "too late")

        # 7. Purchase what the finalised plan says, per supplier, and receive it ----------------------
        offers = {o["id"]: o for ln in plan["lines"] for o in sup.offers_for_variant(real, ln["variant_id"])}
        to_buy = [ln for ln in plan["lines"] if ln["effective_qty"] > 0]
        by_supplier: dict[int, list[dict]] = {}
        for ln in to_buy:
            o = offers[ln["supplier_offer_id"]]
            by_supplier.setdefault(o["supplier_id"], []).append(
                {"variant_id": ln["variant_id"], "quantity": ln["effective_qty"],
                 "actual_unit_cost_paise": o["unit_cost_paise"], "gst_rate_bp": o["gst_rate_bp"]})
        stock_before = {ln["variant_id"]: inv.current_stock(real, ln["variant_id"]) for ln in plan["lines"]}
        order_day = f"{demo_run['as_of_month']}-01"
        pids = [pur.create_purchase(real, s, order_day, lines, submission_key=f"e2e-{s}").purchase_id
                for s, lines in by_supplier.items()]
        assert pur.create_purchase(real, next(iter(by_supplier)), order_day, next(iter(by_supplier.values())),
                                   submission_key=f"e2e-{next(iter(by_supplier))}").duplicate, "double-click safe"
        for pid in pids:
            pur.receive_purchase(real, pid, order_day)
        for ln in plan["lines"]:
            assert inv.current_stock(real, ln["variant_id"]) == stock_before[ln["variant_id"]] + ln["effective_qty"]
        with pytest.raises(Exception, match="(?i)already received"):
            pur.receive_purchase(real, pids[0], order_day)

        # 8. Reports agree with the records ----------------------------------------------------------
        mode = DataMode.REAL.value
        plan_rep = rp.build(real, "plan", mode, run_id=plan_id)
        budget = {r[0]: r[2] for r in plan_rep.section("Budget and storage").rows}
        assert budget["Spend counted against budget (₹)"] == rupees(plan["totals"]["effective_budget_paise"])
        kinds = {r["SKU"]: r["Kind"] for r in plan_rep.section("Plan lines").records()}
        assert kinds[target["sku"]] == rp.KIND_OVERRIDE
        cost_rep = rp.build(real, "purchase_costs", mode)
        lines = cost_rep.section("Purchase lines").records()
        assert {r["Purchase"] for r in lines} == set(pids)
        assert sum(r["Quantity"] for r in lines) == sum(ln["effective_qty"] for ln in to_buy)
        adj = rp.build(real, "adjustments", mode)
        assert any("E2E: already bought elsewhere" in str(r) for s in adj.sections for r in s.rows)
        sales_rep = rp.build(real, "sales_summary", mode)
        per_item = {r["SKU"]: r for r in sales_rep.sections[1].records()} if len(sales_rep.sections) > 1 else {}
        assert per_item, "sales summary has a per-item table"
        for key in rp.REPORTS:
            params = {"run_id": plan_id} if key in ("plan", "unmet") else {"run_id": run.run_id} if key == "forecast" else {}
            report = rp.build(real, key, mode, **params)
            assert render.to_xlsx(report)[:2] == b"PK"
            for section in report.sections:
                rows = list(csv.reader(io.StringIO(render.to_csv(section).decode("utf-8-sig"))))
                assert rows[0] == section.headers and len(rows) == len(section.rows) + 1

        # 9. Backup -> change -> restore returns to the backed-up state ------------------------------
        counts = {t: real.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]          # constant table names
                  for t in ("variant", "stock_movement", "purchase", "recommendation_run", "audit_log")}
        info = bk.create_manual_backup(real, paths, DataMode.REAL)   # its BACKUP entry is written after the copy
        inv.adjust_stock(real, to_buy[0]["variant_id"], -1, "E2E: after the backup")

    outcome = bk.restore(paths, DataMode.REAL, paths.backup_dir(DataMode.REAL) / info["file"], bk.CONFIRM_WORD)
    assert outcome.restored_from == info["file"] and outcome.safety_copy_verified, outcome
    with open_database(real_db, DataMode.REAL, paths) as real:
        after = {t: real.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in counts}
        assert after["stock_movement"] == counts["stock_movement"]
        assert after["audit_log"] == counts["audit_log"] + 1, "only the RESTORE entry is added"
        assert real.execute("SELECT action FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()[0] == "RESTORE"
        assert {k: v for k, v in after.items() if k != "audit_log"} == {k: v for k, v in counts.items() if k != "audit_log"}

    # 10. The DEMO database was never touched by any REAL step ---------------------------------------
    with open_connection(demo_db) as demo:
        assert _series(demo) == demo_series
        assert demo.execute("SELECT COUNT(*) FROM purchase WHERE notes LIKE 'E2E%'").fetchone()[0] == 0
        assert st.get_settings(demo)["shop_name"] != "E2E synthetic shop"
