"""Dashboard page (Phase 8). Layout only — numbers come from dashboard.logic (read-only).

Streamlit runs this file as the page; the functions above the last block draw its parts.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from common import ui as charts
from common import ui as state
from common.core import format_inr
from common.files import month_label
from common.ui import (current_appearance, data_kind_legend, explain_unavailable, flag_advice, flag_title, page_header, searchable_table)
from dashboard import logic as ds


# ================================================================== dashboard screen
# Dashboard layout (Phase 8). Every number comes from dashboard.logic (read-only).

STATUS_ICON = {ds.OUT_OF_STOCK: "⛔", ds.BELOW_SAFETY: "🔻", ds.SHORT_NEXT_MONTH: "⚠️", ds.NO_FORECAST: "❔", ds.OK: "✅"}


def _status(code: str) -> str:
    return f"{STATUS_ICON[code]} {ds.STATUS_TEXT[code]}"


def render(conn) -> None:
    o = ds.overview(conn)
    theme = current_appearance()[0]
    if not o["stock"] and not o["items"]["paused"]:
        return                  # no items yet: page_header already points to Upload data
    _kpis(o)
    _notices(o)
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Items needing attention")
        if o["attention"]:
            st.dataframe(pd.DataFrame([{"Status": _status(r["status"]), "SKU": r["sku"], "Item": r["item"],
                                        "Why": r["why"], "In stock": r["stock"], "On order": r["on_order"],
                                        "Safety stock": r["safety"],
                                        "Next month forecast": None if r["next_forecast"] is None else round(r["next_forecast"])}
                                       for r in o["attention"]]),
                         hide_index=True, width="stretch", column_config={"Why": st.column_config.TextColumn(width="large")})
            with st.expander("Read the explanations in full"):
                st.markdown("\n".join(f"- **{r['sku']}** — {_status(r['status'])}: {r['why']}" for r in o["attention"]))
        else:
            st.success("No item is out of stock, below safety stock or likely to run short next month.")
    with right:
        st.subheader("Units sold per month")
        if o["trend"]:
            st.altair_chart(charts.sales_trend_chart(o["trend"], theme), width="stretch")
            st.caption("All items together, last 12 months. Bars are split by where the number came from: "
                       "dated sales or the owner's monthly totals (never both for the same item and month).")
        else:
            explain_unavailable("The sales trend", "No sales are recorded for the last 12 months.",
                                "Enter or import sales on **Sales Data**.")
    _item_chart(conn, o, theme)
    _demand_patterns(conn)
    _stock_table(o)
    _data_quality(o)
    data_kind_legend(["actual", "owner_total", "forecast", "recommendation", "estimate"])


def _kpis(o: dict) -> None:
    c = st.columns(4)
    attention = len(o["attention"])
    c[0].metric("Active items", o["items"]["active"],
                help=f"{o['items']['paused']} temporarily unavailable, {o['items']['discontinued']} discontinued "
                     "(not counted).")
    c[1].metric("Need attention", attention, help="Out of stock, below safety stock, or may run short next month.")
    fc = o["forecast"]
    c[2].metric("Latest forecast", f"#{fc['run_id']}" if fc else "None",
                help="Forecasts use complete months only." if fc else "Run one on the Predictions page.")
    if fc:
        c[2].caption(f"Forecasts 3 months from {month_label(fc['as_of_month'])}: {fc['tested']} tested on past months, "
                     f"{fc['untested']} untested, {fc['no_data']} without data")
    plan = o["plan"]
    c[3].metric("Latest purchase plan", f"#{plan['run_id']} · {plan['status'].title()}" if plan else "None",
                help="Recommendations only — nothing is ordered automatically.")
    if plan:
        c[3].caption(f"{format_inr(plan['spend_paise'])} of {format_inr(plan['budget_paise'])} budget · "
                     f"{plan['buying']} item(s) to buy · {plan['unmet']} with unmet need")


def _notices(o: dict) -> None:
    if o["forecast"] is None:
        explain_unavailable("Forecast-based stock checks", "No forecast has been run, so stock is compared only "
                            "with safety stock.", "Run a forecast on **Predictions**.")
    elif o["forecast_outdated"]:
        st.warning(f"The latest forecast starts from {month_label(o['forecast']['as_of_month'])}, but "
                   f"{month_label(o['current_month'])} has begun. Run the forecast again so new sales are used.",
                   icon=":material/update:")
    if o["plan"] and o["plan"]["stale"]:
        st.warning(f"Purchase plan #{o['plan']['run_id']} was made from an older forecast "
                   f"(#{o['plan']['forecast_run_id']}). Create a new plan on **Stock Optimizer** before buying.",
                   icon=":material/history:")


def _item_chart(conn, o: dict, theme: str) -> None:
    st.subheader("Sales history and forecast for one item")
    items = o["stock"]
    if not items:
        return
    pick = st.selectbox("Item", items, key="dash_item", format_func=lambda r: f"{r['sku']} — {r['item']}")
    run_id = o["forecast"]["run_id"] if o["forecast"] else None
    data = ds.item_history_and_forecast(conn, pick["variant_id"], run_id)
    if not data["history"] and not data["forecast"]:
        explain_unavailable("A chart for this item", "No sales are recorded for it.", "Enter its sales on **Sales Data**.")
        return
    st.altair_chart(charts.history_forecast_chart(data["history"], data["forecast"], theme), width="stretch")
    st.caption("Bars: units sold per month (● dated sales or ■ owner's monthly total). Dashed line with ◆: forecast "
               "units per month; shaded band: how far this method was off on past months (not a guarantee). "
               + ("No forecast for this item in the latest run." if not data["forecast"] else ""))


def _demand_patterns(conn) -> None:
    """Items that rise and fall together: eigen-decomposition of the sales correlation matrix."""
    st.subheader("Items that sell together")
    p = ds.demand_patterns(conn)
    if p is None:
        explain_unavailable("This analysis", "It needs at least 6 months of sales for 2 or more items that vary.",
                            "Keep recording sales; it appears automatically.")
        return
    k = len(p["items"])
    c = st.columns(3)
    c[0].metric("Shared pattern explains", f"{p['shared_share']:.0%}",
                help="Largest eigenvalue λ1 of the correlation matrix ÷ number of items: the share of all "
                     "month-to-month variation that is one common rise-and-fall (e.g. school reopening).")
    c[1].metric("Second pattern explains", f"{p['second_share']:.0%}",
                help="Second eigenvalue λ2 ÷ number of items.")
    c[2].metric("Items compared", k, help=f"The {k} best-selling active items whose sales vary, over "
                f"{len(p['months'])} complete months.")
    groups = p["second_share"] >= 0.15
    df = pd.DataFrame([{"SKU": r["sku"], "Item": r["item"], "Follows the shared pattern": round(r["follows_shared"], 2),
                        **({"Group": r["group"]} if groups else {}), "Units in period": round(r["total"])}
                       for r in p["items"]])
    st.dataframe(df, hide_index=True, width="stretch", column_config={
        "Follows the shared pattern": st.column_config.ProgressColumn(
            min_value=-1.0, max_value=1.0, format="%.2f",
            help="Correlation between the item's monthly sales and the shared pattern (−1 … 1).")})
    st.caption("Items near 1 rise and fall with the rest of the shop: order them together before busy months. "
               "Items near 0 follow their own rhythm. "
               + ("Group A and group B tend to move in opposite directions (second eigenvector)."
                  if groups else "No clear second pattern (λ2 explains under 15 %), so no groups are shown."))
    with st.expander("How this is computed: Jacobi rotation and power methods", icon=":material/functions:"):
        jac, pw = p["jacobi"], p["power"]
        st.markdown(f"1. **Correlation matrix** R ({k} × {k}) of the items' monthly sales: R_ij = 1 means items i "
                    "and j always move together.")
        st.dataframe(pd.DataFrame(p["correlation"], index=p["labels"], columns=p["labels"]).round(2), width="stretch")
        st.markdown(f"2. **Jacobi rotation method** finds all eigenvalues of the symmetric matrix R: "
                    f"{jac.iterations} rotations, each zeroing the largest off-diagonal entry ({jac.stop_reason}).  \n"
                    "Eigenvalues: " + ", ".join(f"λ{i + 1} = {v:.3f}" for i, v in enumerate(p["eigenvalues"]))
                    + f" (they add up to {k}, the number of items).")
        if pw.ok:
            agree = abs(pw.value["eigenvalue"] - p["eigenvalues"][0]) < 1e-4
            st.markdown(f"3. **Power method** cross-check of the dominant eigenvalue: λ1 = {pw.display} after "
                        f"{pw.iterations} iterations — " + ("agrees with Jacobi." if agree else "does NOT agree with Jacobi."))
        else:
            st.markdown(f"3. **Power method** cross-check: {pw.summary}")
        st.caption("Follows the shared pattern = v1_i·√λ1 (v1 = first eigenvector); Group = sign of v2_i. "
                   "Correlation says items move together, not that one causes the other.")


def _stock_table(o: dict) -> None:
    st.subheader("Stock status of all active items")
    df = pd.DataFrame([{"Status": _status(r["status"]), "SKU": r["sku"], "Item": r["item"], "Category": r["category"],
                        "In stock": r["stock"], "On order": r["on_order"], "Safety stock": r["safety"],
                        "Next month forecast": None if r["next_forecast"] is None else round(r["next_forecast"], 1),
                        "Why": r["why"]} for r in o["stock"]])
    searchable_table(df, "dash_stock", filters=["Status", "Category"], download_name="stock_status.csv",
                     search_label="Search items")
    st.caption("Status rules: out of stock → below safety stock → may run short next month (stock + on order < "
               "forecast + safety) → no forecast → OK. Early warnings only; Stock Optimizer decides what to buy.")


def _data_quality(o: dict) -> None:
    fc = o["forecast"]
    if not fc or not fc["flags"]:
        return
    warnings = [f for f in fc["flags"] if f["severity"] == "WARNING"]
    st.subheader(f"Data-quality notes from forecast #{fc['run_id']}")
    st.caption(f"{len(warnings)} warning(s) and {len(fc['flags']) - len(warnings)} information note(s). "
               "Warnings mean a forecast is less reliable — they do not stop the app.")
    df = pd.DataFrame([{"Severity": "Warning" if f["severity"] == "WARNING" else "Info", "SKU": f["sku"],
                        "Issue": flag_title(f["code"]), "What to do": flag_advice(f["code"]), "Details": f["message"],
                        "Item": f["item"]} for f in fc["flags"]])
    shown = searchable_table(df, "dash_flags", filters=["Severity", "Issue"], search_label="Search notes",
                             column_config={"What to do": st.column_config.TextColumn(width="large"),
                                            "Details": st.column_config.TextColumn(width="large")})
    with st.expander("Read these notes in full"):
        st.markdown("\n".join(f"- **{r['SKU']} · {r['Issue']}** ({r['Severity']}). {r['Details']}  \n  "
                               f"*What to do:* {r['What to do']}" for r in shown.to_dict("records")))


# ================================================================== the page
if __name__ == "__main__":
    page_header("Dashboard", "stock status, items needing attention, and the latest forecast and purchase plan")
    with state.shop_connection() as conn:
        render(conn)
