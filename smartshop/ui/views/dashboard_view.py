"""Dashboard layout (Phase 8). Every number comes from services.dashboard_service (read-only)."""

from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from smartshop.config import DataMode
from smartshop.core.errors import SmartShopError
from smartshop.demo import sample_shop

from smartshop.core.money import format_inr
from smartshop.io.parsing import month_label
from smartshop.services import dashboard_service as ds
from smartshop.ui import charts
from smartshop.ui.components import data_kind_legend, explain_unavailable, searchable_table
from smartshop.ui.explanations import flag_advice, flag_title
from smartshop.ui.state import flash, get_mode
from smartshop.ui.theme import current_appearance

STATUS_ICON = {ds.OUT_OF_STOCK: "⛔", ds.BELOW_SAFETY: "🔻", ds.SHORT_NEXT_MONTH: "⚠️", ds.NO_FORECAST: "❔", ds.OK: "✅"}


def _status(code: str) -> str:
    return f"{STATUS_ICON[code]} {ds.STATUS_TEXT[code]}"


def render(conn) -> None:
    o = ds.overview(conn)
    theme = current_appearance()[0]
    if not o["stock"] and not o["items"]["paused"]:
        explain_unavailable("The dashboard", "There are no active items in this database yet.",
                            "Add products and variants on **Shop Settings**, then record sales on **Sales Data**.")
        _offer_sample_data(conn)
        return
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
    _stock_table(o)
    _data_quality(o)
    data_kind_legend(["actual", "owner_total", "forecast", "recommendation", "estimate"])


def _offer_sample_data(conn) -> None:
    """DEMO only: fill the empty practice database with the sample shop (never offered in REAL mode)."""
    if get_mode() is not DataMode.DEMO or not sample_shop.is_empty(conn):
        return
    with st.container(border=True):
        st.markdown("**Practice with sample data?** Loads a small stationery shop (11 items, 12 months of sales, "
                    "3 suppliers) into the **DEMO** database, then runs a forecast and a purchase plan. "
                    "The real-shop database is not touched.")
        if st.button("Load sample shop into DEMO", type="primary", key="load_sample"):
            started = time.perf_counter()
            with st.spinner("Creating sample items and sales, running the forecast and the purchase plan…"):
                try:
                    created = sample_shop.load_sample_shop(conn)
                except SmartShopError as exc:
                    st.error(str(exc))
                    return
            flash(f"Sample shop loaded in {time.perf_counter() - started:.1f} s: {created['items']} items, "
                  f"{created['dated_sales']} dated sales, {created['monthly_totals']} monthly totals, "
                  f"forecast #{created['forecast_run']}, plan #{created['plan']}.")
            st.rerun()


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
