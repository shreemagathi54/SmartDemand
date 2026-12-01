"""Sales Data: monthly overview with source mode, manual entry, corrections."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from smartshop.core.money import format_inr, parse_rupees
from smartshop.io.parsing import month_label
from smartshop.services import catalogue_service as cat
from smartshop.services import sales_service as sales
from smartshop.ui import charts
from smartshop.ui.components import explain_unavailable
from smartshop.ui.state import run_action, submission_key
from smartshop.ui.theme import current_appearance
from smartshop.ui.views.catalogue_view import variant_label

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
