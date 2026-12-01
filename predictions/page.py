"""Predictions page: run and inspect forecasts. Layout only — the logic is in predictions/logic.py.

Streamlit runs this file as the page; the functions above the last block draw its parts.
"""

from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from common import ui as charts
from common import ui as state
from common.core import SmartShopError
from common.scl.interpolation import LABELS as INTERPOLATION_LABELS
from common.ui import (current_appearance, data_kind_legend, explain_unavailable, flag_advice, flag_title, flash, page_header, rotate_submission_key, searchable_table, submission_key)
from predictions import logic as fs
from predictions.forecasting import METHODS, MISSING_EXCLUDE, MISSING_INTERPOLATE, MISSING_ZERO, Settings
from shop_settings import products as cat
from shop_settings.page import variant_label


# ================================================================== forecast screens
# Predictions page: run forecasts, compare items, inspect one item with its chart (Phases 5 and 8).

SOURCE_TEXT = {"TRANSACTIONS": "● Actual dated sales", "MONTHLY_TOTAL": "■ Owner's monthly total",
               "NONE": "No sales recorded"}
MISSING_TEXT = {
    MISSING_INTERPOLATE: "Estimate them from the months before and after (Newton interpolation)",
    MISSING_ZERO: "Treat them as zero sales",
    MISSING_EXCLUDE: "Leave out everything before the gap",
}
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
    policy = st.selectbox("Months with no sales recorded (between recorded months)", list(MISSING_TEXT),
                          format_func=MISSING_TEXT.get, key="missing_policy",
                          help="Up to 3 missing months in a row, between two recorded months, can be estimated "
                               "by Newton interpolation. Missing months after the last recorded month are always "
                               "treated as zero (estimating them would be extrapolation).")
    note = st.text_input("Note for this run (optional)", key="run_note")
    if st.button("Run forecast now", type="primary"):
        started = time.perf_counter()
        try:
            with st.spinner("Testing each method on past months and forecasting every item…"):
                res = fs.run_forecast(conn, settings=Settings(missing_policy=policy), manual_methods=dict(overrides),
                                      note=note, submission_key=submission_key("forecast_run"))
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
        assumed = [i["month"] for i in d["inputs"] if i["origin"] == "ASSUMED_ZERO"]
        estimated = [f"{i['month']} ≈ {i['quantity']:.1f}" for i in d["inputs"] if i["origin"] == "INTERPOLATED"]
        st.caption("History exactly as saved with this run (not today's data). Bars: ● actual dated sales, ■ owner's "
                   "monthly total. Dashed ◆ line: forecast; band: past-error range."
                   + (f" Months with no sales recorded, treated as 0: {', '.join(assumed)}." if assumed else "")
                   + (f" Months with no sales recorded, estimated by Newton interpolation: {', '.join(estimated)}."
                      if estimated else ""))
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
    if d["status"] != "NO_DATA":
        _numerical_methods(conn, run_id, pick["variant_id"], d)
    if d["status"] != "NO_DATA" and st.button("Re-check this forecast from its saved data", key="repro"):
        check = fs.reproduce(conn, run_id, pick["variant_id"])
        (st.success if check["matches"] else st.error)(
            "Recalculated from the saved snapshot: identical result." if check["matches"]
            else f"Recalculation differs: {check['reason']}")


def _iteration_table(result, every: int = 1) -> pd.DataFrame:
    rows = [r for i, r in enumerate(result.table) if i % every == 0 or i == len(result.table) - 1]
    return pd.DataFrame([[c if isinstance(c, str) else (int(c) if col in ("k", "rotation") else float(c))
                          for col, c in zip(result.table_columns, r)] for r in rows], columns=result.table_columns)


def _numerical_methods(conn, run_id: int, variant_id: int, d: dict) -> None:
    """The numerical methods behind this item's forecast, with their working."""
    with st.expander("Numerical methods used for this item", icon=":material/functions:"):
        gaps = d["method_details"].get("interpolated_months", [])
        st.markdown("**1. Missing months: Newton interpolation**")
        if not gaps:
            st.caption("No month between two recorded months was missing, so nothing was estimated.")
        for g in gaps:
            pts = ", ".join(f"{p['month']}: {p['quantity']:g}" for p in g["points"])
            st.markdown(f"- **{g['month']}** ≈ **{g['estimate']:.2f}** units, by "
                        f"*{INTERPOLATION_LABELS[g['method']]}* through {pts}."
                        + (f" (The polynomial gave {g['raw_estimate']:.2f}; sales cannot be negative, so 0 is used.)"
                           if g["raw_estimate"] < 0 else ""))
            st.dataframe(pd.DataFrame(g["table"], columns=g["table_columns"]), hide_index=True, width="stretch")
        if gaps:
            st.caption("x = month number in the history (0 = oldest month on record). Newton forward/backward need "
                       "equally spaced months (here every 2nd month, centred on the gap); divided differences allow "
                       "any spacing. Forward is used near the start of the history, backward near the end. Only months "
                       "BETWEEN recorded months are estimated: interpolation is never used to predict the future.")

        st.markdown("**2. Straight-line trend (TREND): least squares solved by Gauss-Seidel**")
        w = fs.trend_numerics(conn, run_id, variant_id)
        if w is None:
            st.caption("Fewer than 4 months of history: the TREND method was not used.")
            return
        (n, s1), (_, s2) = w.matrix
        st.markdown(f"Normal equations (XᵀX)·[a, b] = Xᵀy for y ≈ a + b·t:  \n"
                    f"`[{n:g} {s1:g}; {s1:g} {s2:g}] · [a, b] = [{w.rhs[0]:g}, {w.rhs[1]:g}]`")
        gs, jac = w.gauss_seidel, w.jacobi
        same = gs.ok and jac.ok and max(abs(p - q) for p, q in zip(gs.value, jac.value)) < 1e-6
        c = st.columns(3)
        c[0].metric("Gauss-Seidel", f"{gs.iterations} iterations", help=gs.stop_reason)
        c[1].metric("Jacobi (cross-check)", f"{jac.iterations} iterations", help=jac.stop_reason)
        c[2].metric("Same answer", "Yes" if same else "No")
        if gs.ok:
            st.markdown(f"Intercept a = **{gs.value[0]:.4f}**, slope b = **{gs.value[1]:+.4f}** units per month.")
        st.caption(f"Both converge because XᵀX is symmetric positive-definite: the spectral radius of the iteration "
                   f"matrix is ρ = {w.rho_gauss_seidel:.3f} (Gauss-Seidel) and {w.rho_jacobi:.3f} (Jacobi), both "
                   "< 1. Since ρ_GS = ρ_J² here, Gauss-Seidel needs about half as many iterations.")
        if gs.table:
            st.dataframe(_iteration_table(gs, every=max(1, len(gs.table) // 12)), hide_index=True, width="stretch")
            st.caption("Gauss-Seidel iterations (every few rows shown). Stops when the largest change is below 1e-12.")

        st.markdown("**3. Is the system well-conditioned? Power and inverse power methods**")
        big, small = w.largest, w.smallest
        c = st.columns(3)
        c[0].metric("Largest eigenvalue (power)", big.display or "—", help=big.summary)
        c[1].metric("Smallest eigenvalue (inverse power, σ = 0)", small.display or "—", help=small.summary)
        c[2].metric("Condition number λmax/λmin", f"{w.condition:.1f}" if w.condition else "—")
        if w.condition:
            st.caption(f"Rounding errors in a, b can grow at most about {w.condition:.0f}-fold, so roughly "
                       f"{max(0, 15 - len(str(int(w.condition))))} of the ~15 significant digits of a computer number "
                       "stay correct: far more than the 4 decimals shown. "
                       f"Power method: {big.iterations} iterations; inverse power: {small.iterations} iterations.")


# ================================================================== the page
if __name__ == "__main__":
    page_header("Predictions", "3-month demand forecasts, tested on past months. Forecasts are estimates, not guarantees.")
    data_kind_legend(["actual", "owner_total", "forecast"])

    with state.shop_connection() as conn:
        render_run(conn)
        st.divider()
        render_results(conn)
