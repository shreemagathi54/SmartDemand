"""Sales Data page: monthly overview, entry, corrections, import and export.

Streamlit runs this file as the page; the functions above the last block draw its parts.
"""

from __future__ import annotations

import time
from datetime import date

import pandas as pd
import streamlit as st

from common import ui as charts
from common import ui as state
from common.core import format_inr, parse_rupees, SmartShopError
from common.files import month_label
from common.ui import (current_appearance, data_kind_legend, explain_unavailable, flash, page_header, run_action, submission_key)
from sales_data import import_files as imp
from sales_data import logic as exp
from sales_data import logic as sales
from shop_settings import products as cat
from shop_settings.page import variant_label


# ================================================================== sales screens
# Sales Data: monthly overview with source mode, manual entry, corrections.

SOURCE_MARK = {sales.TRANSACTIONS: "D", sales.MONTHLY_TOTAL: "M"}


def recent_months(n: int = 24, today: date | None = None) -> list[str]:
    t = today or date.today()
    y, m, out = t.year, t.month, []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def render_overview(conn) -> None:
    rows = sales.monthly_series(conn)
    if not rows:
        explain_unavailable("A sales overview", "No sales are recorded in this database yet.",
                            "Use **Enter sales** or **Import**.")
        return
    st.caption("Each cell is one month's quantity. **D** = summed from dated sales (actual), **M** = the owner's "
               "monthly total. A month never uses both sources, so nothing is double-counted.")
    df = pd.DataFrame([{"Item": f"{r['sku']} — {r['product_name']} / {r['label']}", "Month": r["month"],
                        "Cell": f"{r['quantity']} {SOURCE_MARK[r['source']]}"} for r in rows])
    pivot = df.pivot(index="Item", columns="Month", values="Cell").fillna("–")
    pivot = pivot[sorted(pivot.columns)]
    c1, c2 = st.columns([2, 1])
    text = c1.text_input("Search items", key="sales_overview_search", placeholder="SKU, product or variant…")
    months = list(pivot.columns)
    last_n = c2.select_slider("Months shown", options=[3, 6, 12, 24, len(months)] if len(months) > 24 else
                              sorted({min(3, len(months)), min(6, len(months)), min(12, len(months)), len(months)}),
                              value=min(12, len(months)), key="sales_overview_months")
    shown = pivot[months[-last_n:]]
    if text.strip():
        shown = shown[shown.index.str.lower().str.contains(text.strip().lower(), regex=False)]
    st.caption(f"Showing {len(shown)} of {len(pivot)} item(s), last {last_n} month(s) with data.")
    st.dataframe(shown, width="stretch")
    items = sorted({(r["variant_id"], f"{r['sku']} — {r['product_name']} / {r['label']}") for r in rows}, key=lambda t: t[1])
    pick = st.selectbox("Chart for item", items, format_func=lambda t: t[1], key="sales_chart_item")
    history = [{"month": r["month"], "quantity": r["quantity"], "source": r["source"]}
               for r in rows if r["variant_id"] == pick[0]]
    st.altair_chart(charts.history_forecast_chart(history, [], current_appearance()[0]), width="stretch")
    st.caption("Units sold per month for this item: ● actual dated sales, ■ owner's monthly total. "
               "Forecasts are on the Predictions page.")


def render_entry(conn) -> None:
    variants = cat.search_variants(conn)
    if not variants:
        st.info("Add products and variants first (Shop Settings).")
        return
    left, right = st.columns(2)
    with left:
        st.markdown("**Dated sale**")
        with st.form("sale_entry", clear_on_submit=True):
            v = st.selectbox("Item", variants, format_func=variant_label)
            day = st.date_input("Sale date", value=date.today(), max_value=date.today())
            qty = st.number_input("Quantity sold", min_value=1, value=1, step=1)
            price = st.text_input("Unit selling price ₹ (optional)")
            reduce = st.checkbox("Also reduce current stock", value=True,
                                 help="Tick for sales happening now. Leave unticked for old sales typed in later.")
            key = submission_key("sale_entry")
            if st.form_submit_button("Save sale"):
                run_action(lambda: sales.add_transaction(
                    conn, v["id"], day, int(qty), parse_rupees("Unit price", price) if price.strip() else None,
                    reduce_stock=reduce, submission_key=key),
                    lambda r: f"Sale saved for {v['sku']}." + "".join(f" ⚠ {w}" for w in r.warnings), form="sale_entry")
    with right:
        st.markdown("**Monthly total**")
        v2 = st.selectbox("Item ", variants, format_func=variant_label, key="mt_variant")
        month = st.selectbox("Month", recent_months(), format_func=month_label, key="mt_month")
        state = sales.month_state(conn, v2["id"], month)
        if state.source == sales.TRANSACTIONS:
            st.warning(f"This month is counted from **{state.transaction_count} dated sale(s) = {state.quantity}**. "
                       "A monthly total cannot be added (it would double-count). Use the Corrections tab to "
                       "replace the month with a total if the dated sales are wrong.")
            return
        st.caption(f"Current source: **{sales.SOURCE_LABELS[state.source]}**"
                   + (f" = {state.quantity}" if state.quantity is not None else ""))
        with st.form("total_entry"):
            qty2 = st.number_input("Total sold in the month", min_value=0, value=int(state.quantity or 0), step=1)
            if st.form_submit_button("Save monthly total"):
                run_action(lambda: sales.set_monthly_total(conn, v2["id"], month, int(qty2)),
                           lambda r: f"Monthly total {r['action']} for {v2['sku']} {month_label(month)}.")


def render_corrections(conn) -> None:
    variants = cat.search_variants(conn)
    if not variants:
        return
    c1, c2 = st.columns(2)
    v = c1.selectbox("Item", variants, format_func=variant_label, key="corr_variant")
    month = c2.selectbox("Month", recent_months(), format_func=month_label, key="corr_month")
    state = sales.month_state(conn, v["id"], month)
    st.write(f"Source for {month_label(month)}: **{sales.SOURCE_LABELS[state.source]}**"
             + (f" — quantity {state.quantity}" if state.quantity is not None else ""))
    if state.source == sales.TRANSACTIONS:
        txs = sales.list_transactions(conn, variant_id=v["id"], month_from=month, month_to=month)
        st.dataframe(pd.DataFrame([{"#": t["id"], "Date": t["sale_date"], "Qty": t["quantity"],
                                    "Price": format_inr(t["unit_price_paise"]),
                                    "Source": f"import row {t['source_row']}" if t["import_batch_id"] else "manual"}
                                   for t in txs]), hide_index=True, width="stretch")
        t = st.selectbox("Sale to correct or void", txs, format_func=lambda r: f"#{r['id']} {r['sale_date']} qty {r['quantity']}")
        with st.form(f"fix_{t['id']}"):
            nq = st.number_input("Correct quantity", min_value=1, value=int(t["quantity"]), step=1)
            nd = st.date_input("Correct date", value=date.fromisoformat(t["sale_date"]), max_value=date.today())
            reason = st.text_input("Reason (kept in history)")
            sure_void = st.checkbox(f"Yes, void sale #{t['id']} (it stays in history but no longer counts)")
            a, b = st.columns(2)
            if a.form_submit_button("Save correction"):
                run_action(lambda: sales.correct_transaction(conn, t["id"], reason, sale_date=nd, quantity=int(nq)),
                           "Corrected: old entry voided, new entry saved.")
            if b.form_submit_button("Void this sale"):
                if not sure_void:
                    st.error("Tick the confirmation box to void this sale.")
                else:
                    run_action(lambda: sales.void_transaction(conn, t["id"], reason), f"Sale #{t['id']} voided.")
        with st.form(f"replace_{v['id']}_{month}"):
            st.markdown("**Replace the whole month with one total**")
            q = st.number_input("Monthly total", min_value=0, value=int(state.quantity), step=1)
            reason2 = st.text_input("Reason", key="replace_reason")
            sure = st.checkbox(f"Void all {state.transaction_count} dated sales of this month (they stay in history)")
            if st.form_submit_button("Replace month", disabled=False):
                if not sure:
                    st.error("Tick the confirmation box first.")
                else:
                    run_action(lambda: sales.replace_month_with_total(conn, v["id"], month, int(q), reason2),
                               lambda n: f"{n} dated sale(s) voided; monthly total saved.")
    elif state.source == sales.MONTHLY_TOTAL:
        with st.form(f"clear_{v['id']}_{month}"):
            reason = st.text_input("Reason for clearing this monthly total")
            sure = st.checkbox("Yes, clear this monthly total (the month will then count as no sales recorded)")
            if st.form_submit_button("Clear monthly total (allows dated sales for this month)"):
                if not sure:
                    st.error("Tick the confirmation box to clear the monthly total.")
                else:
                    run_action(lambda: sales.clear_monthly_total(conn, v["id"], month, reason), "Monthly total cleared.")
    else:
        st.caption("Nothing recorded for this month.")


# ================================================================== import and export screens
# Sales import (preview -> confirm -> save), exports and import history.

def render_import(conn) -> None:
    kind = st.radio("What does the file contain?", [imp.TX, imp.MT], format_func=imp.KIND_LABELS.get,
                    horizontal=True, key="imp_kind")
    st.caption("Required columns — " + imp.column_guidance(kind))
    if not imp.template_items(conn):
        explain_unavailable("A template", "There are no active items in your catalogue yet.",
                            "Add the items you sell on **Shop Settings → Products & variants**; the template then lists them.")
        return
    st.markdown("**1. Download the template for your shop** — it already lists your items"
                + (" and the last 12 months; just type the quantities." if kind == imp.MT else "; add one row per sale."))
    t1, t2 = st.columns(2)
    t1.download_button("Download Excel template (recommended)", imp.template(conn, kind, "xlsx"),
                       f"sales_{kind.lower()}_template.xlsx", type="primary", key=f"tpl_xlsx_{kind}")
    t2.download_button("Download CSV template", imp.template(conn, kind, "csv"), f"sales_{kind.lower()}_template.csv",
                       "text/csv", key=f"tpl_csv_{kind}")
    st.caption("The Excel template only accepts valid values: your SKUs and months from dropdowns, whole-number "
               "quantities, dates up to today. Rows you leave empty are skipped.")
    st.markdown("**2. Upload the filled-in file**")

    upload = st.file_uploader("Choose a CSV or Excel (.xlsx) file", type=["csv", "xlsx"], key=f"imp_file_{kind}")
    if upload is None:
        return
    data = upload.getvalue()
    replace = st.checkbox("Replace existing monthly totals for the same months", value=False,
                          disabled=kind != imp.MT, key="imp_replace")
    first = imp.preview_import(conn, kind, upload.name, data, replace_existing_totals=replace)
    cmap = first.column_map
    if first.headers:
        with st.expander("Column mapping", expanded=bool(first.errors and any(i.row_number is None for i in first.errors))):
            options = [None] + first.headers
            for f in imp.FIELDS[kind]:
                current = cmap.get(f.name)
                cmap[f.name] = st.selectbox(f"{f.label}{' *' if f.required else ''}", options,
                                            index=options.index(current) if current in options else 0,
                                            format_func=lambda o: "— not in file —" if o is None else o,
                                            key=f"map_{kind}_{f.name}")
    started = time.perf_counter()
    with st.spinner("Checking every row of the file…"):
        pv = imp.preview_import(conn, kind, upload.name, data, column_map=cmap, replace_existing_totals=replace)
    skipped = [f"{pv.unfilled_rows_skipped} left empty"] if pv.unfilled_rows_skipped else []
    skipped += [f"{pv.unchanged_rows_skipped} same as already saved"] if pv.unchanged_rows_skipped else []
    st.caption(f"Checked {pv.data_rows} row(s) in {time.perf_counter() - started:.2f} s. Nothing is saved yet."
               + (f" Skipped (nothing to change): {', '.join(skipped)}." if skipped else ""))
    if not pv.rows and not pv.errors and skipped:
        st.info("Nothing new to save: every row is either empty or already saved. Type the quantities in the "
                "template and upload it again.")
        return

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Data rows in file", pv.data_rows)
    m2.metric("Valid rows", len(pv.rows))
    m3.metric("Errors", len(pv.errors))
    m4.metric("Warnings", len(pv.warnings))
    if pv.issues:
        st.dataframe(pd.DataFrame([{"Row": i.row_number or "(file)", "Severity": i.severity, "Column": i.column,
                                    "Problem": i.message, "Value": i.value} for i in pv.issues]),
                     hide_index=True, width="stretch")
        st.download_button("Download problem report (CSV)", imp.issues_report_csv(pv), "import_problems.csv", "text/csv")
    if pv.rows:
        st.markdown("**Preview of rows that will be saved**" if not pv.errors else
                    "**Valid rows** — nothing is saved until every error is fixed (all-or-nothing)")
        st.dataframe(pd.DataFrame([{"Row": r.row_number, "SKU": r.sku, "Date / month": r.period, "Qty": r.quantity,
                                    "Replaces": r.replaces_quantity} for r in pv.rows[:500]]),
                     hide_index=True, width="stretch")
    if pv.errors:
        st.error("Fix the errors in the file (or the mapping) and upload it again. Nothing has been saved.")
        return
    accept = True
    if pv.warnings:
        accept = st.checkbox(f"I have checked the {len(pv.warnings)} warning(s) and want to import anyway", key="imp_accept")
    if st.button(f"Save {len(pv.rows)} rows", type="primary", disabled=not (pv.can_commit and accept)):
        try:
            with st.spinner(f"Saving {len(pv.rows)} rows in one transaction (all or nothing)…"):
                res = imp.commit_import(conn, kind, upload.name, data, cmap, replace, accept_warnings=accept)
        except SmartShopError as exc:
            st.error(str(exc))
            return
        flash(f"Import #{res.batch_id} saved: {res.inserted} new, {res.replaced} replaced.")
        st.rerun()


def render_export(conn) -> None:
    st.markdown("**Download sales data** (first columns match the import templates, so files can be re-imported)")
    for title, fn in [("Monthly series (what forecasting uses)", exp.export_monthly_series),
                      ("Dated sales", exp.export_transactions), ("Monthly totals", exp.export_monthly_totals)]:
        c1, c2, c3 = st.columns([2, 1, 1])
        c1.write(title)
        for col, fmt in ((c2, "csv"), (c3, "xlsx")):
            name, data = fn(conn, fmt)
            col.download_button(fmt.upper(), data, name, key=f"dl_{name}")
    st.markdown("**Import history**")
    batches = sales.list_import_batches(conn)
    if batches:
        st.dataframe(pd.DataFrame([{"#": b["id"], "When (UTC)": b["created_at"], "Type": imp.KIND_LABELS[b["kind"]],
                                    "File": b["file_name"], "Rows": b["rows_accepted"],
                                    "Fingerprint": b["file_sha256"][:12]} for b in batches]),
                     hide_index=True, width="stretch")
    else:
        st.caption("No imports yet.")


# ================================================================== the page
if __name__ == "__main__":
    page_header("Sales Data", "one source per item and month: dated sales OR the owner's monthly total")
    data_kind_legend(["actual", "owner_total"])

    with state.shop_connection() as conn:
        tabs = st.tabs(["Monthly overview", "Enter sales", "Corrections", "Import", "Export & history"],
                       key="sales_tab", on_change="rerun")          # stay on the same tab after saving
        with tabs[0]:
            render_overview(conn)
        with tabs[1]:
            render_entry(conn)
        with tabs[2]:
            render_corrections(conn)
        with tabs[3]:
            render_import(conn)
        with tabs[4]:
            render_export(conn)
