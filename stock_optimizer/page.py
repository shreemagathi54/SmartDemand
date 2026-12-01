"""Stock Optimizer page: create, inspect and override purchase plans. Layout only.

Streamlit runs this file as the page; the functions above the last block draw its parts.
"""

from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from common import ui as charts
from common import ui as state
from common.core import format_inr, parse_rupees, SmartShopError
from common.ui import (confirm_gate, current_appearance, data_kind_legend, flash, page_header, run_action, searchable_table, submission_key)
from shop_settings import settings as settings_service
from stock_optimizer import logic as rs
from stock_optimizer.logic import cost_source_label
from stock_optimizer.optimizer import REASON_TEXT


# ================================================================== purchase plan screens
# Stock Optimizer page: create, inspect, override, finalise purchase plans (Phases 6 and 8).

def render_new_plan(conn) -> None:
    s = settings_service.get_settings(conn)
    with st.form("new_plan"):
        st.markdown("**Plan settings — for this plan only (saved shop settings are not changed)**")
        c1, c2, c3 = st.columns(3)
        budget = c1.text_input("Budget (₹)", value=f"{s['default_budget_paise'] / 100:.2f}")
        capacity = c2.number_input("Total storage capacity (litres)", min_value=0.0,
                                   value=float(s["storage_capacity_litres"]), step=10.0)
        review = c3.number_input("Review period (months)", min_value=1, max_value=6, value=int(s["review_period_months"]))
        include_gst = c1.checkbox("Include GST in the budget", value=True)
        basis = c2.radio("Cost basis", ["ESTIMATED", "LAST_ACTUAL"], horizontal=True,
                         format_func={"ESTIMATED": "Estimated (price list)",
                                      "LAST_ACTUAL": "Last actual purchase price"}.get)
        note = c3.text_input("Note (optional)")
        key = submission_key("new_plan")
        if st.form_submit_button("Create purchase plan", type="primary"):
            def make():
                opts = rs.PlanOptions(budget_paise=parse_rupees("Budget", budget), storage_capacity_litres=capacity,
                                      review_period_months=int(review), include_gst=include_gst, cost_basis=basis,
                                      note=note)
                with st.spinner("Checking stock, forecasts, pack sizes, budget and storage for every item…"):
                    started = time.perf_counter()
                    result = rs.create_plan(conn, opts, submission_key=key)
                    st.session_state["plan_seconds"] = time.perf_counter() - started
                st.session_state["plan_pick"] = result.run_id      # show the plan just created
                return result
            run_action(make, lambda r: (f"This request was already saved as plan #{r.run_id}; no second plan was made."
                                        if r.duplicate else
                                        f"Plan #{r.run_id} saved: buy {r.buying} item(s) for "
                                        f"{format_inr(r.total_budget_paise)}; {r.unmet} item(s) with unmet need "
                                        f"(built in {st.session_state.get('plan_seconds', 0):.2f} s)."), form="new_plan")


def render_plan(conn) -> None:
    plans = rs.list_plans(conn)
    if not plans:
        st.info("No purchase plan yet. Run a forecast (Predictions), then create a plan above.")
        return
    run_id = st.selectbox("Plan", [p["id"] for p in plans], key="plan_pick",
                          format_func=lambda i: next(f"#{p['id']} · {p['created_at'][:16].replace('T', ' ')} UTC · "
                                                     f"{p['status']} · budget {format_inr(p['budget_paise'])}"
                                                     for p in plans if p["id"] == i))
    plan = rs.get_plan(conn, run_id)
    t = plan["totals"]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Spend (effective)", format_inr(t["effective_budget_paise"]),
              help="Compared with the budget; includes GST if the plan includes GST.")
    m2.metric("Budget", format_inr(plan["budget_paise"]))
    m3.metric("Storage used / free", f"{t['effective_litres']:.1f} / {plan['storage_free_litres']:.1f} L")
    m4.metric("Items with unmet need", len(plan["unmet"]))
    st.caption(f"Costs: {'GST included' if plan['include_gst'] else 'GST excluded'} · basis "
               f"{'estimated price list' if plan['cost_basis'] == 'ESTIMATED' else 'last actual purchase prices'} · "
               f"forecast run #{plan['forecast_run_id']} · algorithm {plan['algorithm_version']}. "
               "This is a priority-based recommendation, not a guaranteed optimum.")
    for n in plan["notes"]:
        st.warning(n)
    for v in plan["effective_violations"]:
        st.error(f"Plan limit broken by an owner override (accepted): {v}")

    df = pd.DataFrame([{
        "#": ln["priority"], "SKU": ln["sku"], "Urgency": ln["urgency"], "Target": ln["target_qty"],
        "Available": ln["inputs"]["stock"] + ln["inputs"]["on_order"], "Need": ln["need_qty"],
        "▲ Recommended packs": ln["original_packs"],
        "✎ Owner override": "" if ln["override_packs"] is None else str(ln["override_packs"]),
        "Qty to buy": ln["effective_qty"], "Cost": format_inr(ln["effective_cash_paise"]),
        "Cost source": cost_source_label(ln["cost_source"]), "Result": REASON_TEXT[ln["reason_code"]],
    } for ln in plan["lines"]])
    searchable_table(df, "plan_lines", filters=["Urgency", "Result"], search_label="Search plan lines",
                     download_name=f"purchase_plan_{run_id}.csv")
    st.caption("▲ = the optimiser's recommendation (never changed afterwards). ✎ = the owner's decision, saved with a "
               "reason; 'Qty to buy' and 'Cost' use the override when there is one. Target and Need come from the "
               "◆ forecast plus safety stock; costs from the supplier price list are estimates.")
    if any(ln["effective_qty"] or ln["need_qty"] for ln in plan["lines"]):
        st.altair_chart(charts.plan_chart(plan["lines"], current_appearance()[0]), width="stretch")
        st.caption("Bars: ▲ units the plan buys (after any override). Tick: units needed to reach the target. "
                   "A bar shorter than its tick means the need is not fully met (see below). Highest priority first.")

    if plan["unmet"]:
        with st.expander(f"Why {len(plan['unmet'])} item(s) cannot reach their target"):
            for ln in plan["unmet"]:
                st.markdown(f"**{ln['sku']}** — short by {ln['need_qty'] - ln['original_qty']} unit(s). {ln['explanation']}")

    pick = st.selectbox("Explain / override an item", plan["lines"], key="line_pick",
                        format_func=lambda ln: f"{ln['sku']} — {ln['urgency']}")
    st.write(pick["explanation"])
    if plan["status"] != "DRAFT":
        st.info(f"This plan is {plan['status'].lower()}; it can no longer be changed.")
        return
    with st.form(f"override_{pick['line_id']}"):
        packs = st.number_input("Owner's number of packs", min_value=0, step=1,
                                value=int(pick["effective_packs"]))
        reason = st.text_input("Reason (required, kept in history)")
        accept = st.checkbox("I accept that this may break the plan's budget/storage/minimum-order limits")
        if st.form_submit_button("Save override"):
            try:
                msgs = rs.set_override(conn, pick["line_id"], int(packs), reason, accept_violations=accept)
            except SmartShopError as exc:
                st.error(str(exc))
            else:
                flash("Override saved." + (" Accepted: " + "; ".join(msgs) if msgs else ""))
                st.rerun()
    if pick["override_packs"] is not None and st.button("Remove override"):
        run_action(lambda: rs.clear_override(conn, pick["line_id"], "Removed on the Stock Optimizer page"),
                   "Override removed; the original recommendation applies.")
    st.markdown("**Finish this plan** — both actions are permanent: a finalised or discarded plan can no longer be changed.")
    c1, c2 = st.columns(2)
    with c1:
        ok_final = confirm_gate(f"finalise_{run_id}", f"I have checked plan #{run_id} and want to finalise it.")
        if st.button("Finalise plan", disabled=not ok_final, type="primary"):
            run_action(lambda: rs.finalise(conn, run_id), f"Plan #{run_id} finalised.")
    with c2:
        ok_discard = confirm_gate(f"discard_{run_id}", f"I want to discard plan #{run_id} (it stays in history).")
        if st.button("Discard plan", disabled=not ok_discard):
            run_action(lambda: rs.discard(conn, run_id, "Discarded on the Stock Optimizer page"), f"Plan #{run_id} discarded.")


# ================================================================== the page
if __name__ == "__main__":
    page_header("Stock Optimizer", "purchase recommendations within budget, storage, pack-size and supplier limits")
    data_kind_legend(["forecast", "recommendation", "estimate"])

    with state.shop_connection() as conn:
        render_new_plan(conn)
        st.divider()
        render_plan(conn)
