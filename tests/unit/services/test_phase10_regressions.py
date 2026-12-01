"""Regression tests for the defects found in the Phase 10 QA pass (docs/TEST_MATRIX.md, QA-01 … QA-04).

Each test failed before its fix. The defects were all low severity; see the matrix for details.
"""

from __future__ import annotations

import io

from datetime import date

import numpy as np
import openpyxl
import pytest

from smartshop.core.errors import ValidationError
from smartshop.io import tabular
from smartshop.numerics.lab import run
from smartshop.reporting.model import rupees
from smartshop.services import catalogue_service as cat
from smartshop.services import forecast_service as fs
from smartshop.services import import_service as imp
from smartshop.services import purchase_service as pur
from smartshop.services import recommendation_service as rs
from smartshop.services import report_service as rp
from smartshop.services import sales_service as sales
from smartshop.services import supplier_service as sup




def _two_sheet_workbook() -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = "Read me"
    wb.active.append(["These are my shop's sales for August"])
    ws = wb.create_sheet("Sales")
    ws.append(["sku", "date", "quantity"])
    ws.append(["P-1", date(2026, 8, 3), 4])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_qa01_data_on_a_later_sheet_is_explained(conn):
    pid = cat.create_product(conn, cat.create_category(conn, "Pens"), "Pen")
    cat.create_variant(conn, pid, "P-1", "Blue", 0.01)
    pv = imp.preview_import(conn, imp.TX, "aug.xlsx", _two_sheet_workbook(), today=date(2026, 10, 12))
    assert not pv.can_commit, "still refused: only the first sheet is read"
    messages = " ".join(i.message for i in pv.errors)
    assert "first sheet ('Read me')" in messages and "'Sales'" in messages, messages


def test_qa01_empty_first_sheet_names_the_other_sheets(conn):
    wb = openpyxl.Workbook()
    wb.active.title = "Blank"
    wb.create_sheet("Sales").append(["sku", "date", "quantity"])
    buf = io.BytesIO()
    wb.save(buf)
    pv = imp.preview_import(conn, imp.TX, "aug.xlsx", buf.getvalue(), today=date(2026, 10, 12))
    assert any("'Blank' is empty" in i.message and "'Sales'" in i.message for i in pv.errors), pv.errors


def test_qa01_single_sheet_files_get_no_sheet_message(conn):
    data = tabular.write_xlsx(["code", "when"], [["P-1", "2026-08-01"]])
    pv = imp.preview_import(conn, imp.TX, "one.xlsx", data, today=date(2026, 10, 12))
    assert pv.errors and not any("sheet" in i.message for i in pv.errors)


QA02_CASE = {"A": [[1e300, -1e300, -1e300], [1e300, 1e300, 1.0], [1e300, 1e-300, -1e300]],
             "b": [9.458753990018078, 3.0253176692184383, -0.1983192529847937],
             "x0": [0.11862730992536674, 0.9465569683712411, -0.8460233194122302],
             "tolerance": 1e-10, "max_iterations": 200}


@pytest.mark.parametrize("method", ["JACOBI_LINEAR", "GAUSS_SEIDEL"])
def test_qa02_large_residual_after_convergence_is_warned(method):
    r = run(method, dict(QA02_CASE))
    residual = float(np.max(np.abs(np.array(QA02_CASE["A"]) @ np.array(r.value) - np.array(QA02_CASE["b"]))))
    assert r.status == "CONVERGED" and residual > 1e-3                 # the stopping test was met; A·x ≠ b
    assert any("residual" in w.lower() and "large" in w.lower() for w in r.warnings), r.warnings


@pytest.mark.parametrize("method", ["JACOBI_LINEAR", "GAUSS_SEIDEL"])
def test_qa02_no_false_alarm_on_well_scaled_systems(method):
    rng = np.random.default_rng(10)
    for _ in range(300):
        n = int(rng.integers(2, 6))
        a = rng.uniform(-10, 10, (n, n))
        a[np.diag_indices(n)] = np.abs(a).sum(axis=1) + rng.uniform(0.5, 5, n)       # strictly dominant
        b = rng.uniform(-100, 100, n)
        tol = float(rng.choice([1e-4, 1e-6, 1e-8]))
        r = run(method, {"A": a.tolist(), "b": b.tolist(), "x0": [0.0] * n, "tolerance": tol, "max_iterations": 500})
        assert r.status == "CONVERGED"
        assert not any("residual" in w.lower() for w in r.warnings), (a, b, tol, r.warnings)


def test_qa03_clearing_an_override_on_a_finalised_plan_is_a_readable_refusal(conn, shop):
    months = [f"2026-{m:02d}" for m in range(1, 10)]
    for m in months:
        sales.set_monthly_total(conn, shop["blue"], m, 60)
    fs.run_forecast(conn, as_of_month="2026-10")
    plan = rs.get_plan(conn, rs.create_plan(conn).run_id)
    blue = next(ln for ln in plan["lines"] if ln["variant_id"] == shop["blue"])
    rs.set_override(conn, blue["line_id"], 0, "bought elsewhere")
    rs.finalise(conn, plan["id"])
    with pytest.raises(ValidationError, match="finalised"):
        rs.clear_override(conn, blue["line_id"], "too late")
    assert rs.get_plan(conn, plan["id"])["lines"][0]["override_packs"] == 0, "the override is unchanged"


def test_qa04_average_unit_cost_rounds_half_up_like_all_money(conn, shop):
    sid = sup.list_suppliers(conn)[0]["id"]
    for day, cost in (("2026-09-01", 100), ("2026-09-02", 101)):      # ₹1.00 and ₹1.01, no GST
        pur.create_purchase(conn, sid, day, [{"variant_id": shop["blue"], "quantity": 1,
                                              "actual_unit_cost_paise": cost, "gst_rate_bp": 0}])
    item = next(x for x in rp.build(conn, "purchase_costs", "TEST").section("By item").records()
                if x["SKU"] == "GP-BLU-05")
    assert item["Units"] == 2 and item["Total paid incl. GST (₹)"] == rupees(201)
    assert item["Average unit cost incl. GST (₹)"] == rupees(101), "100.5 paise rounds half up to 101"


def test_qa05_exports_label_estimated_and_actual_costs_differently(conn, shop):
    """ACCEPTANCE P6: the plan report said the raw code 'ESTIMATE_PRICE_LIST'; it now uses the page's words,
    and actual invoice costs are only in the purchase-cost report, labelled as actual."""
    for m in [f"2026-{k:02d}" for k in range(1, 10)]:
        sales.set_monthly_total(conn, shop["blue"], m, 60)
    fs.run_forecast(conn, as_of_month="2026-10")
    est = rs.create_plan(conn).run_id
    p = pur.create_purchase(conn, shop["erode"], "2026-09-01", [{"variant_id": shop["blue"], "quantity": 20,
                                                                 "actual_unit_cost_paise": 800, "gst_rate_bp": 1800}])
    pur.receive_purchase(conn, p.purchase_id, "2026-09-02")
    act = rs.create_plan(conn, rs.PlanOptions(cost_basis="LAST_ACTUAL")).run_id

    def source(run_id):
        rows = rp.build(conn, "plan", "TEST", run_id=run_id).section("Plan lines").records()
        return next(r["Cost source"] for r in rows if r["SKU"] == "GP-BLU-05")
    assert source(est) == "Estimate (price list)"
    assert source(act).startswith(f"Actual: last purchase #{p.purchase_id} (2026-09-01)")
    notes = " ".join(rp.build(conn, "purchase_costs", "TEST").section("Purchase lines").notes)
    assert "Actual invoice costs" in notes and "not the price list" in notes
