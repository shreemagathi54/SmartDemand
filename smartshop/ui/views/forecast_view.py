"""Predictions page: run forecasts, compare items, inspect one item with its chart (Phases 5 and 8)."""

from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from smartshop.core.errors import SmartShopError
from smartshop.forecasting.methods import METHODS
from smartshop.services import catalogue_service as cat
from smartshop.services import forecast_service as fs
from smartshop.ui import charts
from smartshop.ui.components import explain_unavailable, searchable_table
from smartshop.ui.explanations import flag_advice, flag_title
from smartshop.ui.state import flash, rotate_submission_key, submission_key
from smartshop.ui.theme import current_appearance
from smartshop.ui.views.catalogue_view import variant_label

SOURCE_TEXT = {"TRANSACTIONS": "● Actual dated sales", "MONTHLY_TOTAL": "■ Owner's monthly total",
               "NONE": "No sales recorded (treated as 0)"}
STATUS_LABEL = {"TESTED": "Tested on past months", "UNTESTED": "Untested (short history)", "NO_DATA": "No data"}


def _fmt(x, digits=1):
    return "—" if x is None else f"{x:.{digits}f}"


def render_run(conn) -> None:
    overrides: dict[int, tuple[str, str]] = st.session_state.setdefault("forecast_overrides", {})
    with st.expander("Choose a method manually for an item (optional)"):
        variants = cat.search_variants(conn, statuses={"ACTIVE", "PAUSED"})
        if variants:
            c1, c2 = st.columns(2)
            v = c1.selectbox("Item", variants, format_func=variant_label, key="ovr_variant")
            code = c2.selectbox("Method", [c["code"] for c in fs.method_choices()],
                                format_func=lambda c: f"{c} — {METHODS[c].label}", key="ovr_method")
            reason = st.text_input("Why (kept with the forecast)", key="ovr_reason")
            a, b = st.columns(2)
            if a.button("Use this method for the next run"):
                overrides[v["id"]] = (code, reason)
            if b.button("Clear all manual choices"):
                overrides.clear()
        if overrides:
            names = {v["id"]: v["sku"] for v in variants}
            st.dataframe(pd.DataFrame([{"Item": names.get(k, f"#{k}"), "Method": f"{m} — {METHODS[m].label}",
                                        "Reason": r or "—"} for k, (m, r) in overrides.items()]),
                         hide_index=True, width="stretch")
    note = st.text_input("Note for this run (optional)", key="run_note")
    if st.button("Run forecast now", type="primary"):
        started = time.perf_counter()
        try:
            with st.spinner("Testing each method on past months and forecasting every item…"):
                res = fs.run_forecast(conn, manual_methods=dict(overrides), note=note,
                                      submission_key=submission_key("forecast_run"))
        except SmartShopError as exc:
            st.error(str(exc))
            return
        rotate_submission_key("forecast_run")
        if res.duplicate:
            flash(f"This request was already saved as forecast run #{res.run_id}; no second run was made.")
            st.session_state["selected_run"] = res.run_id
            st.rerun()
        flash(f"Forecast run #{res.run_id} saved for {res.as_of_month}: {res.tested} tested, "
              f"{res.untested} untested, {res.no_data} without data "
              f"(took {time.perf_counter() - started:.1f} s).")
        st.session_state["selected_run"] = res.run_id
        st.rerun()


def render_results(conn) -> None:
    runs = fs.list_runs(conn)
    if not runs:
        st.info("No forecast has been run yet.")
        return
    ids = [r["id"] for r in runs]
    default = ids.index(st.session_state.get("selected_run", ids[0])) if st.session_state.get("selected_run") in ids else 0
    run_id = st.selectbox("Forecast run", ids, index=default, key="run_pick",
                          format_func=lambda i: next(f"#{r['id']} · {r['created_at'][:16].replace('T', ' ')} UTC · "
                                                     f"from {r['as_of_month']} · algorithm {r['algorithm_version']}"
                                                     for r in runs if r["id"] == i))
    rows = fs.run_summary(conn, run_id)
    table = []
    for r in rows:
        line = {"SKU": r["sku"], "Item": f"{r['product_name']} / {r['label']}", "Status": STATUS_LABEL[r["status"]],
                "Method": r["method"] or "—", "Chosen by": r["selection_mode"] or "—", "Months used": r["months_used"],
                "Past MAE (units)": _fmt(r["mae"], 2), "Warnings": sum(f["severity"] == "WARNING" for f in r["flags"])}
        for f in r["forecasts"]:
            rng = f"  ({f['range_low']:.0f}–{f['range_high']:.0f})" if f["range_low"] is not None else ""
            line[f"◆ {f['target_month']}"] = f"{f['forecast_qty']:.1f}{rng}"
        table.append(line)
    searchable_table(pd.DataFrame(table), "fc_table", filters=["Status", "Method"], search_label="Search items",
                     download_name=f"forecast_run_{run_id}.csv")
    st.caption("◆ Forecast units per month (past-error range). The range describes how wrong this method was on "
               "past months; it is not a guarantee and not a confidence level. Untested forecasts have no range. "
               "MAE = mean absolute error on past months, in units.")
    _detail(conn, run_id, rows)


def _detail(conn, run_id: int, rows: list[dict]) -> None:
    pick = st.selectbox("Details for item", rows, format_func=lambda r: f"{r['sku']} — {r['product_name']} / {r['label']}",
                        key="detail_pick")
    d = fs.variant_detail(conn, run_id, pick["variant_id"])
    st.markdown(f"**Explanation:** {d['explanation']}")
    for f in d["flags"]:
        (st.warning if f["severity"] == "WARNING" else st.info)(
            f"**{flag_title(f['code'])}** — {f['message']}  \n*What to do:* {flag_advice(f['code'])}")
    if d["status"] == "NO_DATA":
        explain_unavailable("A forecast for this item", "No complete month of sales was recorded when this run was made.",
                            "Enter its sales on **Sales Data**, then run the forecast again.")
    history = [{"month": i["month"], "quantity": i["quantity"], "source": i["source"]}
               for i in d["inputs"] if i["source"] in charts.SOURCE_KIND]
    forecast = [{"month": f["target_month"], "quantity": f["forecast_qty"], "low": f["range_low"],
                 "high": f["range_high"]} for f in d["forecasts"]]
    if history or forecast:
        st.altair_chart(charts.history_forecast_chart(history, forecast, current_appearance()[0]), width="stretch")
        assumed = [i["month"] for i in d["inputs"] if i["source"] not in charts.SOURCE_KIND]
        st.caption("History exactly as saved with this run (not today's data). Bars: ● actual dated sales, ■ owner's "
                   "monthly total. Dashed ◆ line: forecast; band: past-error range."
                   + (f" Months with no sales recorded, treated as 0: {', '.join(assumed)}." if assumed else ""))
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**History used (saved copy)**")
        st.dataframe(pd.DataFrame([{"Month": i["month"], "Qty": i["quantity"],
                                    "Origin": i["origin"].replace("_", " ").lower(),
                                    "Source": SOURCE_TEXT.get(i["source"], i["source"])}
                                   for i in d["inputs"]]), hide_index=True, width="stretch")
    with c2:
        st.markdown("**Methods tested on past months**")
        if d["evaluations"] and any(e["mae"] is not None for e in d["evaluations"]):
            st.dataframe(pd.DataFrame([{"Method": e["method"], "Chosen": "✓" if e["is_chosen"] else "",
                                        "MAE": _fmt(e["mae"], 2), "RMSE": _fmt(e["rmse"], 2), "Bias": _fmt(e["bias"], 2),
                                        "WAPE": "—" if e["wape"] is None else f"{e['wape']:.0%}",
                                        "Skill vs last month": "—" if e["skill_vs_naive"] is None else f"{e['skill_vs_naive']:+.0%}",
                                        "Past errors": e["n_errors"]} for e in d["evaluations"]]),
                         hide_index=True, width="stretch")
        else:
            st.caption("Not enough history to test methods.")
    if d["status"] != "NO_DATA" and st.button("Re-check this forecast from its saved data", key="repro"):
        check = fs.reproduce(conn, run_id, pick["variant_id"])
        (st.success if check["matches"] else st.error)(
            "Recalculated from the saved snapshot: identical result." if check["matches"]
            else f"Recalculation differs: {check['reason']}")
