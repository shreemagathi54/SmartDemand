"""Shop reports: the report model, Excel/CSV rendering and the 7 report builders.
"""

from __future__ import annotations

import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from common import __version__
from common import files as tabular
from common import repositories as audit_repo
from common import repositories as inv_repo
from common import repositories as pur_repo
from common.core import variant_status_label
from common.files import month_label, parse_date
from dashboard import logic as ds
from predictions import logic as fs
from predictions.forecasting import METHODS
from sales_data import logic as sales
from shop_settings import products as cat
from shop_settings import settings as settings_service
from stock_optimizer import logic as rs
from stock_optimizer import repository as rec_repo
from stock_optimizer.optimizer import EXCL, line_cost, REASON_TEXT


# ================================================================== reporting
# Exports and reports (Phase 9): CSV/XLSX tables, matplotlib charts, shop report,
# academic calculation report. Formats results computed elsewhere; never recomputes logic.


# ================================================================== report model
PAISE = Decimal(100)
TWO_PLACES = Decimal("0.01")


def rupees(paise: int | None) -> Decimal | None:
    """Integer paise -> Decimal rupees with 2 decimals (exact)."""
    return None if paise is None else (Decimal(int(paise)) / PAISE).quantize(TWO_PLACES)


def percent_bp(bp: int | None) -> Decimal | None:
    """Basis points -> percent with 2 decimals (1800 -> 18.00)."""
    return None if bp is None else (Decimal(int(bp)) / PAISE).quantize(TWO_PLACES)


@dataclass
class Section:
    title: str
    headers: list[str]
    rows: list[list[Any]]
    notes: list[str] = field(default_factory=list)

    def column(self, header: str) -> list[Any]:
        i = self.headers.index(header)
        return [r[i] for r in self.rows]

    def records(self) -> list[dict[str, Any]]:
        return [dict(zip(self.headers, r)) for r in self.rows]


@dataclass
class Report:
    key: str
    title: str
    meta: list[tuple[str, Any]]                      # shown on the "About" sheet
    sections: list[Section]
    definitions: list[str] = field(default_factory=list)

    def section(self, title: str) -> Section:
        return next(s for s in self.sections if s.title == title)


# ================================================================== Excel and CSV rendering
_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def _sheet_name(title: str, used: set[str]) -> str:
    base = _SHEET_BAD.sub(" ", title)[:31].strip() or "Sheet"
    name, n = base, 2
    while name.lower() in used:
        suffix = f" ({n})"
        name, n = base[:31 - len(suffix)] + suffix, n + 1
    used.add(name.lower())
    return name


def _cell(v):
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return tabular.safe_cell(v)


def to_xlsx(report: Report) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    about = wb.active
    about.title = "About"
    about.append([report.title])
    about["A1"].font = Font(bold=True, size=14)
    about.append([])
    for k, v in report.meta:
        about.append([k, _cell(v)])
    if report.definitions:
        about.append([])
        about.append(["What the columns mean"])
        about.cell(about.max_row, 1).font = Font(bold=True)
        for d in report.definitions:
            about.append([_cell(d)])
    about.append([])
    about.append(["Sheets"])
    about.cell(about.max_row, 1).font = Font(bold=True)
    for s in report.sections:
        about.append([s.title, f"{len(s.rows)} row(s)"])
    about.column_dimensions["A"].width = 34
    about.column_dimensions["B"].width = 70

    used = {"about"}
    for s in report.sections:
        ws = wb.create_sheet(_sheet_name(s.title, used))
        ws.append(s.headers)
        for c in ws[1]:
            c.font = Font(bold=True)
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for row in s.rows:
            ws.append([_cell(v) for v in row])
        for j, h in enumerate(s.headers, start=1):
            letter = ws.cell(1, j).column_letter
            if h.endswith("(₹)"):
                for (cell,) in ws.iter_rows(min_row=2, min_col=j, max_col=j):
                    cell.number_format = "#,##0.00"
            width = max([len(str(h))] + [len(str(r[j - 1])) for r in s.rows[:200] if r[j - 1] is not None])
            ws.column_dimensions[letter].width = min(max(10, width + 2), 60)
        ws.freeze_panes = "A2"
        if s.notes:
            ws.append([])
            for n in s.notes:
                ws.append([_cell(n)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(section: Section) -> bytes:
    """One table as CSV (UTF-8 with BOM for Excel). Decimal money is written exactly, e.g. 1290.24."""
    # Decimal stays a number (str(Decimal('1290.24')) == '1290.24'); only text is formula-protected, so a
    # negative amount is never turned into "'-5.00".
    rows = [[("Yes" if v is True else "No" if v is False else v) for v in r] for r in section.rows]
    return tabular.write_csv(section.headers, rows)


def file_stem(report: Report) -> str:
    return re.sub(r"[^a-z0-9]+", "_", report.key.lower()).strip("_")


# ================================================================== report builders
KIND_FORECAST, KIND_RECOMMENDATION, KIND_OVERRIDE = "FORECAST (estimate)", "RECOMMENDATION (optimiser)", "OWNER OVERRIDE"
SOURCE_TEXT = {sales.TRANSACTIONS: "Dated sales (actual)", sales.MONTHLY_TOTAL: "Owner's monthly total"}

REPORTS = {
    "shop_overview": "Shop overview and inventory status",
    "sales_summary": "Historical sales summary",
    "forecast": "Three-month demand forecast",
    "plan": "Purchase recommendations, budget and storage",
    "unmet": "Unmet targets and constraint explanations",
    "adjustments": "Inventory adjustments and owner overrides",
    "purchase_costs": "Purchase-cost history",
}


def _meta(conn, mode: str, extra: list[tuple[str, Any]] | None = None) -> list[tuple[str, Any]]:
    s = settings_service.get_settings(conn)
    return [("Shop", s["shop_name"]), ("Data mode", mode),
            ("Generated (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")),
            ("App version", __version__), *(extra or [])]


def _d(value: Any) -> str | None:
    return None if value in (None, "") else parse_date(value).isoformat()


def _r1(x: float | None) -> Decimal | None:
    return None if x is None else Decimal(str(round(float(x), 1)))


def _r2(x: float | None) -> Decimal | None:
    return None if x is None else Decimal(str(round(float(x), 2)))


# ---------------------------------------------------------------- 1. shop overview
def shop_overview(conn, mode: str) -> Report:
    s = settings_service.get_settings(conn)
    o = ds.overview(conn)
    by_vid = {r["variant_id"]: r for r in o["stock"]}
    items = cat.search_variants(conn)
    inv = []
    for v in items:
        r = by_vid.get(v["id"])
        status = r["status_text"] if r else f"Not checked ({variant_status_label(v['status']).lower()})"
        inv.append([v["sku"], v["product_name"], v["label"], v["category_name"], variant_status_label(v["status"]),
                    v["stock_qty"], v["on_order_qty"], v["safety_stock"], _r1(r["next_forecast"]) if r else None,
                    status, r["why"] if r else "", v["best_supplier"] or "", v["best_pack_size"],
                    rupees(v["est_unit_cost_incl_gst_paise"])])
    fc, plan = o["forecast"], o["plan"]
    summary = [["Active items", o["items"]["active"]], ["Temporarily unavailable items", o["items"]["paused"]],
               ["Discontinued items", o["items"]["discontinued"]],
               ["Units in stock (active items)", sum(r["stock"] for r in o["stock"])],
               ["Units on order (active items)", sum(r["on_order"] for r in o["stock"])],
               *[[f"Items: {ds.STATUS_TEXT[k]}", o["counts"][k]] for k in ds.STATUS_ORDER],
               ["Storage capacity (litres)", s["storage_capacity_litres"]],
               ["Default purchase budget (₹)", rupees(s["default_budget_paise"])],
               ["Latest forecast run", f"#{fc['run_id']} from {fc['as_of_month']}" if fc else "none"],
               ["Latest purchase plan", f"#{plan['run_id']} ({plan['status'].lower()})" if plan else "none"]]
    return Report("shop_overview", REPORTS["shop_overview"], _meta(conn, mode), [
        Section("Summary", ["Measure", "Value"], summary),
        Section("Inventory status", ["SKU", "Product", "Variant", "Category", "Availability", "Stock (units)",
                                     "On order (units)", "Safety stock (units)", "Next-month forecast (units)",
                                     "Status", "Why", "Best supplier", "Pack size",
                                     "Estimated unit cost incl. GST (₹)"], inv,
                notes=["Stock is the sum of the stock ledger. Status rules: as on the Dashboard. Unit cost is an "
                       "estimate from the supplier price list, not an invoice."]),
    ], definitions=["Status: out of stock → below safety stock → may run short next month → no forecast → OK.",
                    "Next-month forecast comes from the latest saved forecast run (an estimate)."])


# ---------------------------------------------------------------- 2. sales summary
def sales_summary(conn, mode: str, month_from: str | None = None, month_to: str | None = None) -> Report:
    rows = sales.monthly_series(conn, month_from=month_from, month_to=month_to)
    by_month: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    items: dict[str, set] = defaultdict(set)
    per_item: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by_month[r["month"]][r["source"]] += r["quantity"]
        items[r["month"]].add(r["variant_id"])
        per_item[(r["sku"], f"{r['product_name']} / {r['label']}")].append(r)
    monthly = [[m, month_label(m), by_month[m][sales.TRANSACTIONS], by_month[m][sales.MONTHLY_TOTAL],
                by_month[m][sales.TRANSACTIONS] + by_month[m][sales.MONTHLY_TOTAL], len(items[m])]
               for m in sorted(by_month)]
    item_rows = []
    for (sku, name), rs_ in sorted(per_item.items()):
        total = sum(r["quantity"] for r in rs_)
        best = max(rs_, key=lambda r: (r["quantity"], r["month"]))
        item_rows.append([sku, name, len(rs_), total, _r1(total / len(rs_)), best["month"], best["quantity"],
                          sum(r["source"] == sales.TRANSACTIONS for r in rs_),
                          sum(r["source"] == sales.MONTHLY_TOTAL for r in rs_), rs_[0]["month"], rs_[-1]["month"]])
    detail = [[r["sku"], f"{r['product_name']} / {r['label']}", r["month"], r["quantity"], SOURCE_TEXT[r["source"]]]
              for r in rows]
    span = f"{month_from or 'first'} to {month_to or 'latest'}"
    return Report("sales_summary", REPORTS["sales_summary"],
                  _meta(conn, mode, [("Months", span), ("Rows (item-months)", len(rows))]), [
        Section("Monthly totals", ["Month", "Month name", "Dated sales (units)", "Owner's monthly totals (units)",
                                   "Total (units)", "Items with sales data"], monthly),
        Section("Item totals", ["SKU", "Item", "Months with data", "Total (units)", "Average per month with data (units)",
                                "Highest month", "Highest month (units)", "Months from dated sales",
                                "Months from owner's totals", "First month", "Last month"], item_rows),
        Section("Monthly detail", ["SKU", "Item", "Month", "Units", "Source"], detail),
    ], definitions=["Each item-month has exactly one source: summed dated sales or the owner's monthly total, "
                    "never both, so totals are not double-counted.",
                    "Months with no record are not listed (they are not assumed to be zero here)."])


# ---------------------------------------------------------------- 3. forecast
def forecast_report(conn, mode: str, run_id: int) -> Report:
    run = fs.get_run(conn, run_id)
    rows = fs.run_summary(conn, run_id)
    forecasts, evals, flags, expl = [], [], [], []
    for r in rows:
        item = f"{r['product_name']} / {r['label']}"
        d = fs.variant_detail(conn, run_id, r["variant_id"])
        if not d["forecasts"]:
            forecasts.append(["NO FORECAST", r["sku"], item, r["status"], r["method"] or "", r["selection_mode"] or "",
                              r["months_used"], None, None, None, None])
        for f in d["forecasts"]:
            forecasts.append([KIND_FORECAST, r["sku"], item, r["status"], r["method"] or "", r["selection_mode"] or "",
                              r["months_used"], f["target_month"], _r2(f["forecast_qty"]), _r2(f["range_low"]),
                              _r2(f["range_high"])])
        for e in d["evaluations"]:
            evals.append([r["sku"], e["method"], METHODS[e["method"]].label if e["method"] in METHODS else "",
                          bool(e["is_chosen"]), _r2(e["mae"]), _r2(e["rmse"]),
                          None if e["wape"] is None else _r2(e["wape"] * 100), _r2(e["bias"]), e["n_errors"],
                          None if e["skill_vs_naive"] is None else _r2(e["skill_vs_naive"] * 100), e["reason"] or ""])
        for fl in r["flags"]:
            flags.append([r["sku"], item, fl["severity"], fl["code"], fl["message"]])
        expl.append([r["sku"], item, r["explanation"], r["range_note"] or ""])
    settings = run["settings"]
    meta = _meta(conn, mode, [("Forecast run", f"#{run_id}"), ("Created (UTC)", run["created_at"]),
                              ("Forecast starts", run["as_of_month"]), ("Horizon (months)", run["horizon_months"]),
                              ("History used (max months)", run["history_months"]),
                              ("Algorithm version", run["algorithm_version"]),
                              ("Missing months policy", settings.get("missing_policy", "")),
                              ("Input fingerprint (SHA-256)", run["input_sha256"]), ("Note", run["note"] or "")])
    return Report("forecast", f"{REPORTS['forecast']} — run #{run_id}", meta, [
        Section("Forecasts", ["Kind", "SKU", "Item", "Status", "Method", "Chosen by", "Months used", "Month",
                              "Forecast (units)", "Range low (units)", "Range high (units)"], forecasts,
                notes=["The range is the forecast adjusted by the middle 80 % of this method's past errors; it is "
                       "not a guarantee or a confidence level. Untested forecasts have no range."]),
        Section("Method evaluation", ["SKU", "Method", "Method name", "Chosen", "MAE (units)", "RMSE (units)", "WAPE (%)",
                                      "Bias (units)", "Past errors used", "Skill vs last month (%)", "Why chosen"], evals,
                notes=["Values are exactly those saved with the run when the methods were tested on past months. "
                       "Blank = not computed (too little history); nothing is filled in afterwards."]),
        Section("Warnings", ["SKU", "Item", "Severity", "Code", "Message"], flags),
        Section("Explanations", ["SKU", "Item", "Explanation", "Range note"], expl),
    ], definitions=["MAE: mean absolute error on past months (units). RMSE: root mean squared error. "
                    "WAPE: total absolute error ÷ total actual sales. Bias: average (forecast − actual).",
                    "Skill vs last month: how much lower the error is than simply repeating last month."])


# ---------------------------------------------------------------- 4. plan (budget & storage)
def _plan_meta(conn, mode: str, plan: dict) -> list[tuple[str, Any]]:
    return _meta(conn, mode, [("Purchase plan", f"#{plan['id']}"), ("Status", plan["status"]),
                              ("Created (UTC)", plan["created_at"]), ("Forecast run used", f"#{plan['forecast_run_id']}"),
                              ("Algorithm version", plan["algorithm_version"]),
                              ("Cost basis", "Estimated (price list)" if plan["cost_basis"] == "ESTIMATED"
                               else "Last actual purchase price"),
                              ("GST counted against the budget", "Yes" if plan["include_gst"] else "No"),
                              ("Input fingerprint (SHA-256)", plan["input_sha256"]), ("Note", plan["note"] or "")])


def plan_report(conn, mode: str, run_id: int) -> Report:
    plan = rs.get_plan(conn, run_id)
    t, lines = plan["totals"], plan["lines"]
    cap, before = plan["storage_capacity_litres"], plan["storage_used_before"]

    def usage(prefix: str) -> list[Any]:
        spend = t[f"{prefix}_budget_paise"]
        litres = t[f"{prefix}_litres"]
        return [rupees(spend), rupees(t[f"{prefix}_cash_paise"]),
                rupees(sum(ln[f"{prefix}_gst_paise"] for ln in lines)),
                rupees(plan["budget_paise"] - spend),
                _r1(100 * spend / plan["budget_paise"]) if plan["budget_paise"] else None,
                _r2(litres), _r2(cap - before - litres), _r1(100 * (before + litres) / cap) if cap else None]
    labels = ["Spend counted against budget (₹)", "Cash to pay incl. GST (₹)", "GST in the plan (₹)",
              "Budget left (₹)", "Budget used (%)", "Storage added by the plan (litres)",
              "Storage free after the plan (litres)", "Storage used after the plan (%)"]
    rec, eff = usage("original"), usage("effective")
    budget_rows = [["Budget (₹)", rupees(plan["budget_paise"]), rupees(plan["budget_paise"])],
                   ["Storage capacity (litres)", _r2(cap), _r2(cap)],
                   ["Storage used before the plan (litres)", _r2(before), _r2(before)],
                   *[[lab, a, b] for lab, a, b in zip(labels, rec, eff)]]
    line_rows = []
    for ln in lines:
        line_rows.append([KIND_OVERRIDE if ln["override_packs"] is not None else KIND_RECOMMENDATION, ln["priority"],
                          ln["sku"], f"{ln['product_name']} / {ln['label']}", ln["urgency"], ln["target_qty"],
                          ln["inputs"]["stock"], ln["inputs"]["on_order"], ln["need_qty"], ln["pack_size_snapshot"],
                          ln["original_packs"], ln["override_packs"], ln["override_reason"] or "",
                          ln["effective_packs"], ln["effective_qty"], rupees(ln["effective_excl_paise"]),
                          rupees(ln["effective_gst_paise"]), rupees(ln["effective_cash_paise"]),
                          _r2(ln["effective_litres"]), rs.cost_source_label(ln["cost_source"]), REASON_TEXT[ln["reason_code"]]])
    return Report("plan", f"{REPORTS['plan']} — plan #{run_id}", _plan_meta(conn, mode, plan), [
        Section("Budget and storage", ["Measure", "As recommended", "After owner overrides"], budget_rows,
                notes=["'As recommended' is the optimiser's plan; 'After owner overrides' uses the owner's quantities "
                       "where set. The plan is a priority-based recommendation, not a guaranteed optimum."]),
        Section("Plan lines", ["Kind", "Priority", "SKU", "Item", "Urgency", "Target (units)", "Stock (units)",
                               "On order (units)", "Need (units)", "Pack size", "Recommended packs", "Override packs",
                               "Override reason", "Packs to buy", "Units to buy", "Cost excl. GST (₹)", "GST (₹)",
                               "Cash incl. GST (₹)", "Storage (litres)", "Cost source", "Result"], line_rows),
    ], definitions=["Kind: RECOMMENDATION = the optimiser's quantity is used; OWNER OVERRIDE = the owner changed it "
                    "(the recommendation is still shown in 'Recommended packs').",
                    "Costs are computed per line with GST rounded half up to the paisa, as stored in the plan."])


# ---------------------------------------------------------------- 5. unmet targets & constraints
def unmet_report(conn, mode: str, run_id: int) -> Report:
    plan = rs.get_plan(conn, run_id)
    t = plan["totals"]
    unmet = [[ln["sku"], f"{ln['product_name']} / {ln['label']}", ln["urgency"], ln["target_qty"],
              ln["inputs"]["stock"] + ln["inputs"]["on_order"], ln["need_qty"], ln["original_qty"],
              ln["need_qty"] - ln["original_qty"], REASON_TEXT[ln["reason_code"]], ln["explanation"]]
             for ln in plan["unmet"]]
    cap_free = plan["storage_capacity_litres"] - plan["storage_used_before"]
    checks = [
        ["Budget (as recommended)", f"{rupees(t['original_budget_paise'])} of {rupees(plan['budget_paise'])}",
         "within limit" if t["original_budget_paise"] <= plan["budget_paise"] else "OVER the limit"],
        ["Budget (after overrides)", f"{rupees(t['effective_budget_paise'])} of {rupees(plan['budget_paise'])}",
         "within limit" if t["effective_budget_paise"] <= plan["budget_paise"] else "OVER the limit"],
        ["Storage (as recommended)", f"{t['original_litres']:.2f} L of {cap_free:.2f} L free",
         "within limit" if t["original_litres"] <= cap_free + 1e-9 else "OVER the limit"],
        ["Storage (after overrides)", f"{t['effective_litres']:.2f} L of {cap_free:.2f} L free",
         "within limit" if t["effective_litres"] <= cap_free + 1e-9 else "OVER the limit"],
        *[["Independent validator (after overrides)", msg, "VIOLATION"] for msg in plan["effective_violations"]],
    ]
    if not plan["effective_violations"]:
        checks.append(["Independent validator (after overrides)", "budget, storage, pack size and minimum order",
                       "no violation"])
    accepted = [[ln["sku"], ln["override_packs"], ln["override_reason"] or "", v]
                for ln in plan["lines"] for v in ln["override_violations"]]
    return Report("unmet", f"{REPORTS['unmet']} — plan #{run_id}", _plan_meta(conn, mode, plan), [
        Section("Unmet targets", ["SKU", "Item", "Urgency", "Target (units)", "Available (units)", "Need (units)",
                                  "Recommended (units)", "Shortfall (units)", "Blocked by", "Explanation"], unmet),
        Section("Constraint checks", ["Check", "Values", "Result"], checks),
        Section("Accepted override violations", ["SKU", "Override packs", "Reason", "Accepted violation"], accepted),
        Section("Plan notes", ["Note"], [[n] for n in plan["notes"]]),
    ], definitions=["Shortfall = units still needed to reach the target after the recommended purchase.",
                    "'Blocked by' is the optimiser's recorded reason (budget, storage, no supplier, paused item, …)."])


# ---------------------------------------------------------------- 6. adjustments & overrides
MOVEMENT_TEXT = {"OPENING": "Opening stock", "ADJUSTMENT": "Adjustment", "RECONCILIATION": "Stock-count correction"}


def adjustments_report(conn, mode: str, date_from: Any = None, date_to: Any = None) -> Report:
    d_from, d_to = _d(date_from), _d(date_to)
    moves = [[m["movement_date"], m["sku"], f"{m['product_name']} / {m['label']}", MOVEMENT_TEXT[m["kind"]],
              m["qty_change"], m["reason"], m["created_at"]]
             for m in inv_repo.all_movements(conn, tuple(MOVEMENT_TEXT), d_from, d_to)]
    counts = [[c["count_date"], c["sku"], f"{c['product_name']} / {c['label']}", c["counted_qty"], c["system_qty"],
               c["difference"], c["reason"]] for c in inv_repo.all_counts(conn, d_from, d_to)]
    overrides = []
    for a in audit_repo.search(conn, entities=["recommendation_override"], date_from=d_from, date_to=d_to, limit=100_000):
        line = rec_repo.get_line(conn, a["entity_id"]) or {}
        before, after = a["before"] or {}, a["after"] or {}
        overrides.append([a["ts"], line.get("run_id"), a["entity_id"], line.get("sku", ""), a["action"],
                          before.get("packs"), after.get("packs") if a["action"] == "OVERRIDE" else None,
                          a["reason"], "; ".join(after.get("accepted_violations") or [])])
    return Report("adjustments", REPORTS["adjustments"],
                  _meta(conn, mode, [("Dates", f"{d_from or 'first'} to {d_to or 'latest'}")]), [
        Section("Stock adjustments", ["Date", "SKU", "Item", "Kind", "Change (units)", "Reason", "Recorded (UTC)"], moves,
                notes=["Sales and purchase receipts are not listed here; they are in the sales and purchase reports."]),
        Section("Stock counts", ["Date", "SKU", "Item", "Counted (units)", "Recorded before count (units)",
                                 "Difference (units)", "Reason"], counts),
        Section("Owner overrides", ["When (UTC)", "Plan", "Line", "SKU", "Action", "Packs before", "Packs after",
                                    "Reason", "Accepted violations"], overrides,
                notes=["From the append-only audit history, so overrides that were later removed (CLEAR) are "
                       "still listed."]),
    ])


# ---------------------------------------------------------------- 7. purchase costs
def purchase_cost_report(conn, mode: str, date_from: Any = None, date_to: Any = None) -> Report:
    d_from, d_to = _d(date_from), _d(date_to)
    lines = pur_repo.all_purchase_lines(conn, d_from, d_to)
    detail, per_item, per_sup = [], defaultdict(list), defaultdict(lambda: [set(), 0, 0])
    for ln in lines:
        c = line_cost(ln["quantity"], ln["actual_unit_cost_paise"], ln["gst_rate_bp"], EXCL)
        unit_incl = line_cost(1, ln["actual_unit_cost_paise"], ln["gst_rate_bp"], EXCL).cash_paise
        detail.append([ln["order_date"], ln["purchase_id"], ln["status"], ln["received_date"] or "", ln["supplier_name"],
                       ln["sku"], f"{ln['product_name']} / {ln['label']}", ln["quantity"],
                       rupees(ln["actual_unit_cost_paise"]), percent_bp(ln["gst_rate_bp"]), rupees(c.excl_paise),
                       rupees(c.gst_paise), rupees(c.cash_paise), rupees(unit_incl)])
        if ln["status"] != "CANCELLED":
            per_item[(ln["sku"], f"{ln['product_name']} / {ln['label']}")].append((ln, c, unit_incl))
            s = per_sup[ln["supplier_name"]]
            s[0].add(ln["purchase_id"]); s[1] += ln["quantity"]; s[2] += c.cash_paise
    items = []
    for (sku, name), xs in sorted(per_item.items()):
        units = sum(x[0]["quantity"] for x in xs)
        paid = sum(x[1].cash_paise for x in xs)
        latest = xs[0]                                    # lines are newest first
        items.append([sku, name, len({x[0]["purchase_id"] for x in xs}), units, rupees(paid),
                      rupees((2 * paid + units) // (2 * units)) if units else None, rupees(min(x[2] for x in xs)),
                      rupees(max(x[2] for x in xs)), rupees(latest[2]), latest[0]["order_date"]])
    suppliers = [[name, len(v[0]), v[1], rupees(v[2])] for name, v in sorted(per_sup.items())]
    return Report("purchase_costs", REPORTS["purchase_costs"],
                  _meta(conn, mode, [("Order dates", f"{d_from or 'first'} to {d_to or 'latest'}")]), [
        Section("Purchase lines", ["Order date", "Purchase", "Status", "Received", "Supplier", "SKU", "Item",
                                   "Quantity", "Unit cost excl. GST (₹)", "GST (%)", "Line excl. GST (₹)", "GST (₹)",
                                   "Line total incl. GST (₹)", "Unit cost incl. GST (₹)"], detail,
                notes=["Actual invoice costs as recorded on Shop Settings → Purchases (not the price list). "
                       "Cancelled orders are listed but left out of the totals below."]),
        Section("By item", ["SKU", "Item", "Purchases", "Units", "Total paid incl. GST (₹)",
                            "Average unit cost incl. GST (₹)", "Lowest unit cost incl. GST (₹)",
                            "Highest unit cost incl. GST (₹)", "Latest unit cost incl. GST (₹)", "Latest order date"], items),
        Section("By supplier", ["Supplier", "Orders", "Units", "Total incl. GST (₹)"], suppliers),
    ], definitions=["GST per line = line amount × rate, rounded half up to the paisa (the same rule as the plans).",
                    "Average unit cost = total paid ÷ units, rounded half up to the paisa."])


def build(conn, key: str, mode: str, **params: Any) -> Report:
    builders = {"shop_overview": shop_overview, "sales_summary": sales_summary, "forecast": forecast_report,
                "plan": plan_report, "unmet": unmet_report, "adjustments": adjustments_report,
                "purchase_costs": purchase_cost_report}
    return builders[key](conn, mode, **params)
