"""Report consistency: every exported value is checked against the saved records with independent SQL,
and the CSV and Excel files are read back and compared with the report tables."""

import csv
import io
from decimal import Decimal

import openpyxl
import pytest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import connect
from smartshop.db.database import create_database
from smartshop.demo.sample_shop import load_sample_shop
from smartshop.numerics import lab
from smartshop.reporting import render
from smartshop.reporting.scl_report import scl_report
from smartshop.services import audit_service as aud
from smartshop.services import catalogue_service as cat
from smartshop.services import inventory_service as inv
from smartshop.services import purchase_service as pur
from smartshop.services import recommendation_service as rs
from smartshop.services import report_service as rp
from smartshop.services import supplier_service as sup


@pytest.fixture
def shop(paths: AppPaths):
    conn = connect(create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths))
    load_sample_shop(conn)
    plan = rs.get_plan(conn, 1)
    blue = next(ln for ln in plan["lines"] if ln["sku"] == "GP-BLU-05")
    rs.set_override(conn, blue["line_id"], blue["effective_packs"] + 1, "Exam rush", accept_violations=True)
    pencil = next(ln for ln in plan["lines"] if ln["sku"] == "PC-HB-10")
    rs.set_override(conn, pencil["line_id"], 0, "Enough at home")
    rs.clear_override(conn, pencil["line_id"], "Changed my mind")
    inv.adjust_stock(conn, blue["variant_id"], -2, "Broken nibs")
    inv.record_stock_count(conn, cat.search_variants(conn, "ER-SM")[0]["id"], 37, reason="Monthly count")
    sid = sup.list_suppliers(conn)[1]["id"]
    vid = cat.search_variants(conn, "PC-HB-10")[0]["id"]
    p1 = pur.create_purchase(conn, sid, "2026-09-02", [{"variant_id": vid, "quantity": 5, "actual_unit_cost_paise": 4733,
                                                        "gst_rate_bp": 1200}]).purchase_id
    pur.receive_purchase(conn, p1, "2026-09-04")
    p2 = pur.create_purchase(conn, sid, "2026-09-10", [{"variant_id": vid, "quantity": 3, "actual_unit_cost_paise": 4999,
                                                        "gst_rate_bp": 1200}]).purchase_id
    pur.cancel_purchase(conn, p2, "Supplier out of stock")
    yield conn
    conn.close()


def q(conn, sql, *params):
    return conn.execute(sql, params).fetchall()


def paise(d: Decimal) -> int:
    return int(d * 100)


def test_shop_overview_matches_ledger(shop):
    r = rp.build(shop, "shop_overview", "DEMO")
    inv_sec = r.section("Inventory status")
    ledger = dict(q(shop, "SELECT v.sku, COALESCE(SUM(m.qty_change), 0) FROM variant v "
                          "LEFT JOIN stock_movement m ON m.variant_id = v.id GROUP BY v.id"))
    assert {rec["SKU"]: rec["Stock (units)"] for rec in inv_sec.records()} == ledger
    assert len(inv_sec.rows) == q(shop, "SELECT COUNT(*) FROM variant")[0][0]
    active = dict(q(shop, "SELECT v.sku, v.status FROM variant v"))
    summary = dict(r.section("Summary").rows)
    assert summary["Units in stock (active items)"] == sum(n for s, n in ledger.items() if active[s] == "ACTIVE")
    assert summary["Temporarily unavailable items"] == 1


def test_sales_summary_matches_monthly_view(shop):
    r = rp.build(shop, "sales_summary", "DEMO")
    by_source = {}
    for month, source, qty in q(shop, "SELECT month, source, SUM(quantity) FROM v_monthly_sales GROUP BY month, source"):
        by_source[(month, source)] = qty
    for rec in r.section("Monthly totals").records():
        m = rec["Month"]
        assert rec["Dated sales (units)"] == by_source.get((m, "TRANSACTIONS"), 0)
        assert rec["Owner's monthly totals (units)"] == by_source.get((m, "MONTHLY_TOTAL"), 0)
    assert sum(r.section("Item totals").column("Total (units)")) == q(shop, "SELECT SUM(quantity) FROM v_monthly_sales")[0][0]
    assert len(r.section("Monthly detail").rows) == q(shop, "SELECT COUNT(*) FROM v_monthly_sales")[0][0]
    window = rp.build(shop, "sales_summary", "DEMO", month_from="2026-06", month_to="2026-06")
    assert [rec["Month"] for rec in window.section("Monthly totals").records()] == ["2026-06"]


def test_forecast_report_uses_saved_values_only(shop):
    r = rp.build(shop, "forecast", "DEMO", run_id=1)
    saved = q(shop, "SELECT v.sku, f.target_month, f.forecast_qty, f.range_low, f.range_high FROM forecast_result f "
                    "JOIN variant v ON v.id = f.variant_id WHERE f.run_id = 1")
    rows = {(x["SKU"], x["Month"]): x for x in r.section("Forecasts").records() if x["Kind"] == "FORECAST (estimate)"}
    assert len(rows) == len(saved)
    for sku, month, qty, low, high in saved:
        x = rows[(sku, month)]
        assert x["Forecast (units)"] == Decimal(str(round(qty, 2)))
        assert (x["Range low (units)"] is None) == (low is None) and (x["Range high (units)"] is None) == (high is None)
    evals = q(shop, "SELECT v.sku, e.method, e.mae, e.wape FROM forecast_evaluation e JOIN variant v ON v.id = e.variant_id "
                    "WHERE e.run_id = 1")
    ev = {(x["SKU"], x["Method"]): x for x in r.section("Method evaluation").records()}
    assert len(ev) == len(evals)
    for sku, method, mae, wape in evals:
        assert (ev[(sku, method)]["MAE (units)"] is None) == (mae is None), "missing metrics must stay blank"
        if mae is not None:
            assert ev[(sku, method)]["MAE (units)"] == Decimal(str(round(mae, 2)))
        if wape is not None:
            assert ev[(sku, method)]["WAPE (%)"] == Decimal(str(round(wape * 100, 2)))
    untested = next(x for x in r.section("Forecasts").records() if x["SKU"] == "FL-A4-CL")
    assert untested["Range low (units)"] is None                   # short history: no fabricated range
    assert dict(r.meta)["Input fingerprint (SHA-256)"] == q(shop, "SELECT input_sha256 FROM forecast_run WHERE id = 1")[0][0]


def test_plan_report_matches_view_and_shows_kinds(shop):
    r = rp.build(shop, "plan", "DEMO", run_id=1)
    lines = r.section("Plan lines").records()
    view = {sku: (cash, litres) for sku, cash, litres in q(
        shop, "SELECT v.sku, r.effective_cash_paise, r.effective_litres FROM v_recommendation_line r "
              "JOIN variant v ON v.id = r.variant_id WHERE r.run_id = 1")}
    assert {x["SKU"]: paise(x["Cash incl. GST (₹)"]) for x in lines} == {s: c for s, (c, _) in view.items()}
    kinds = {x["SKU"]: x["Kind"] for x in lines}
    assert kinds["GP-BLU-05"] == "OWNER OVERRIDE" and kinds["PC-HB-10"] == "RECOMMENDATION (optimiser)"   # cleared
    budget = {row[0]: row[1:] for row in r.section("Budget and storage").rows}
    total_eff = sum(c for c, _ in view.values())
    assert paise(budget["Cash to pay incl. GST (₹)"][1]) == total_eff
    run = q(shop, "SELECT budget_paise, storage_capacity_litres, storage_used_before FROM recommendation_run WHERE id = 1")[0]
    assert paise(budget["Budget (₹)"][0]) == run[0]
    assert paise(budget["Budget left (₹)"][1]) == run[0] - total_eff         # GST included in this plan's budget
    added = sum(lt for _, lt in view.values())
    assert budget["Storage free after the plan (litres)"][1] == Decimal(str(round(run[1] - run[2] - added, 2)))


def test_unmet_report_lists_exactly_the_shortfalls(shop):
    r = rp.build(shop, "unmet", "DEMO", run_id=1)
    expected = {s: need - qty for s, need, qty in q(
        shop, "SELECT v.sku, r.need_qty, r.original_qty FROM v_recommendation_line r JOIN variant v ON v.id = r.variant_id "
              "WHERE r.run_id = 1 AND r.need_qty > r.original_qty")}
    got = {x["SKU"]: x["Shortfall (units)"] for x in r.section("Unmet targets").records()}
    assert got == expected and "CR-24" in got
    assert next(x for x in r.section("Unmet targets").records() if x["SKU"] == "CR-24")["Blocked by"].startswith("Cannot buy")
    results = [row[2] for row in r.section("Constraint checks").rows]
    assert "no violation" in results and "OVER the limit" not in results


def test_adjustments_and_override_history(shop):
    r = rp.build(shop, "adjustments", "DEMO")
    kinds = q(shop, "SELECT COUNT(*) FROM stock_movement WHERE kind IN ('OPENING','ADJUSTMENT','RECONCILIATION')")[0][0]
    assert len(r.section("Stock adjustments").rows) == kinds
    assert any(x["Reason"] == "Broken nibs" and x["Change (units)"] == -2 for x in r.section("Stock adjustments").records())
    count = r.section("Stock counts").records()[0]
    assert count["Counted (units)"] == 37 and count["Difference (units)"] == 37 - count["Recorded before count (units)"]
    actions = [(x["SKU"], x["Action"], x["Reason"]) for x in r.section("Owner overrides").records()]
    assert ("PC-HB-10", "CLEAR", "Changed my mind") in actions and ("GP-BLU-05", "OVERRIDE", "Exam rush") in actions
    none = rp.build(shop, "adjustments", "DEMO", date_from="2000-01-01", date_to="2000-12-31")
    assert all(len(s.rows) == 0 for s in none.sections)


def test_purchase_costs_match_invoices_and_exclude_cancelled_from_totals(shop):
    r = rp.build(shop, "purchase_costs", "DEMO")
    lines = r.section("Purchase lines").records()
    for x in lines:
        qty, unit, gst = x["Quantity"], paise(x["Unit cost excl. GST (₹)"]), int(x["GST (%)"] * 100)
        assert paise(x["Line total incl. GST (₹)"]) == (qty * unit * (10000 + gst) + 5000) // 10000   # SQL rule
    assert {x["Status"] for x in lines} == {"ORDERED", "RECEIVED", "CANCELLED"}
    totals = dict(q(shop, "SELECT s.name, SUM((pl.quantity * pl.actual_unit_cost_paise * (10000 + pl.gst_rate_bp) + 5000) "
                          "/ 10000) FROM purchase_line pl JOIN purchase p ON p.id = pl.purchase_id JOIN supplier s "
                          "ON s.id = p.supplier_id WHERE p.status <> 'CANCELLED' GROUP BY s.name"))
    assert {x["Supplier"]: paise(x["Total incl. GST (₹)"]) for x in r.section("By supplier").records()} == totals
    pencil = next(x for x in r.section("By item").records() if x["SKU"] == "PC-HB-10")
    assert pencil["Units"] == 5 and paise(pencil["Latest unit cost incl. GST (₹)"]) == 5301   # 47.33 + 12 % = 53.0096


@pytest.mark.parametrize("key,params", [("shop_overview", {}), ("sales_summary", {}), ("forecast", {"run_id": 1}),
                                        ("plan", {"run_id": 1}), ("unmet", {"run_id": 1}), ("adjustments", {}),
                                        ("purchase_costs", {})])
def test_excel_and_csv_read_back_equal_the_report(shop, key, params):
    r = rp.build(shop, key, "DEMO", **params)
    wb = openpyxl.load_workbook(io.BytesIO(render.to_xlsx(r)))
    assert wb.sheetnames[0] == "About" and len(wb.sheetnames) == 1 + len(r.sections)
    about = [row for row in wb["About"].values]
    assert about[0][0] == r.title
    for sec, name in zip(r.sections, wb.sheetnames[1:]):
        values = list(wb[name].values)
        assert list(values[0]) == sec.headers
        body = values[1:1 + len(sec.rows)]
        for got, want in zip(body, sec.rows):
            for g, w in zip(got, want):
                if isinstance(w, Decimal):
                    assert Decimal(str(g)) == w
                elif isinstance(w, bool):
                    assert g == ("Yes" if w else "No")
                elif w in (None, ""):
                    assert g in (None, "")
                elif isinstance(w, str) and w.startswith(("=", "+", "-", "@")):
                    assert g == "'" + w
                else:
                    assert g == w
        rows = list(csv.reader(io.StringIO(render.to_csv(sec).decode("utf-8-sig"))))
        assert rows[0] == sec.headers and len(rows) - 1 == len(sec.rows)
        for got, want in zip(rows[1:], sec.rows):
            assert got == [("" if w is None else "Yes" if w is True else "No" if w is False else str(w)
                            if not (isinstance(w, str) and w.startswith(("=", "+", "-", "@"))) else "'" + w) for w in want]


def test_no_contact_details_and_formula_safe(shop):
    pid = cat.create_product(shop, cat.list_categories(shop)[0]["id"], "=HYPERLINK(\"http://x\")")
    cat.create_variant(shop, pid, "EVIL-1", "Test", 0.1)
    blobs = b""
    for key, params in [("shop_overview", {}), ("purchase_costs", {}), ("plan", {"run_id": 1})]:
        r = rp.build(shop, key, "DEMO", **params)
        blobs += render.to_xlsx(r) + b"".join(render.to_csv(s) for s in r.sections)
        for s in r.sections:
            for row in s.rows:
                assert not any("0424" in str(v) or "0427" in str(v) for v in row), "supplier phone leaked"
    wb = openpyxl.load_workbook(io.BytesIO(render.to_xlsx(rp.build(shop, "shop_overview", "DEMO"))))
    products = [row[1] for row in wb["Inventory status"].values]
    assert "'=HYPERLINK(\"http://x\")" in products
    history = aud.search(shop, "Erode Wholesale")
    assert history and all("0424" not in h["change"] for h in history)
    assert any("phone=(hidden)" in h["change"] for h in history)


def test_scl_report_matches_the_result_exactly():
    params = lab.EXAMPLES["GAUSS_SEIDEL"]
    res = lab.run("GAUSS_SEIDEL", params)
    rep = scl_report(res, params)
    meta = dict(rep.meta)
    assert meta["Status"] == "CONVERGED" and meta["Answer (rounded as shown)"] == res.display
    assert meta["Stopped because"] == res.stop_reason and meta["Iterations / rotations"] == res.iterations == 8
    assert rep.section("Table (full precision)").rows == [list(r) for r in res.table]
    assert [s[1] for s in rep.section("Steps").rows] == [s.title for s in res.steps]
    assert rep.section("Answer (full precision)").rows == [[f"x{i + 1}", v] for i, v in enumerate(res.value)]
    wb = openpyxl.load_workbook(io.BytesIO(render.to_xlsx(rep)))
    xl = [list(r) for r in list(wb["Table (full precision)"].values)[1:1 + len(res.table)]]
    # Excel stores ~15 significant digits (found by this test: 0.39999999999999997 came back as 0.4) ...
    assert all(g == pytest.approx(w, rel=1e-14, abs=1e-15) for gr, wr in zip(xl, res.table) for g, w in zip(gr, wr))
    # ... while the CSV keeps every stored digit (Python writes the shortest exact representation).
    rows = list(csv.reader(io.StringIO(render.to_csv(rep.section("Table (full precision)")).decode("utf-8-sig"))))
    assert [[float(x) for x in r] for r in rows[1:]] == [[float(x) for x in r] for r in res.table]


def test_scl_report_for_failed_and_diverged_results():
    bad = lab.run("NEWTON_FORWARD", {"x": "1 2 4", "y": "1 2 3", "at": 2})
    rep = scl_report(bad, {"x": "1 2 4", "y": "1 2 3", "at": 2})
    assert dict(rep.meta)["Status"] == "FAILED" and "Answer (full precision)" not in [s.title for s in rep.sections]
    assert rep.section("Inputs").rows                               # what was typed is kept
    div = lab.run("JACOBI_LINEAR", {"A": "1 2; 3 1", "b": "3 4", "x0": "0 0", "tolerance": 1e-4, "max_iterations": 50})
    rep = scl_report(div)
    assert dict(rep.meta)["Answer (rounded as shown)"].startswith("— no answer")
    assert len(rep.section("Table (full precision)").rows) == len(div.table)


def test_no_placeholder_text_in_any_report(shop):
    """P9 criterion: reports come from computed results, never placeholder text."""
    blobs = []
    for key, params in [("shop_overview", {}), ("sales_summary", {}), ("forecast", {"run_id": 1}),
                        ("plan", {"run_id": 1}), ("unmet", {"run_id": 1}), ("adjustments", {}), ("purchase_costs", {})]:
        r = rp.build(shop, key, "DEMO", **params)
        blobs.append(" ".join(str(v) for v in [r.title, *r.definitions, *(x for kv in r.meta for x in kv)]))
        blobs += [" ".join(str(c) for row in s.rows for c in row) + " ".join(s.notes) for s in r.sections]
    for method in lab.METHODS:
        rep = scl_report(lab.run(method, lab.EXAMPLES[method]), lab.EXAMPLES[method])
        blobs += [" ".join(str(c) for row in s.rows for c in row) for s in rep.sections]
        blobs.append(" ".join(str(x) for kv in rep.meta for x in kv))
    text = " ".join(blobs).lower()
    for word in ("todo", "lorem", "tbd", "placeholder", "xxx", "nan"):
        assert f" {word} " not in f" {text} " and f"{word}:" not in text, word
