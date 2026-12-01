"""Stock tab: adjustments with reasons, physical counts, ledger and cost history."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from smartshop.core.money import format_inr
from smartshop.core.statuses import MOVEMENT_KIND_LABELS
from smartshop.services import catalogue_service as cat
from smartshop.services import inventory_service as inv
from smartshop.services import purchase_service as pur
from smartshop.ui.state import run_action, submission_key
from smartshop.ui.views.catalogue_view import variant_label


def render(conn) -> None:
    variants = cat.search_variants(conn)
    if not variants:
        st.info("Add variants first (Products & variants tab).")
        return
    v = st.selectbox("Item", variants, format_func=variant_label, key="stock_variant_pick")
    vid = v["id"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Current stock", inv.current_stock(conn, vid))
    c2.metric("Safety stock", v["safety_stock"])
    c3.metric("On order", v["on_order_qty"])

    left, right = st.columns(2)
    with left.form(f"adjust_{vid}", clear_on_submit=True):
        st.markdown("**Manual adjustment**")
        qty = st.number_input("Change (+ add, − remove)", value=0, step=1)
        reason = st.text_input("Reason (required)", placeholder="e.g. 3 damaged by water")
        day = st.date_input("Date", value=date.today(), max_value=date.today())
        key = submission_key(f"adjust_{vid}")
        if st.form_submit_button("Record adjustment"):
            run_action(lambda: inv.adjust_stock(conn, vid, int(qty), reason, day, submission_key=key),
                       lambda r: f"Recorded. Stock is now {r.stock_after}." + (" (duplicate ignored)" if r.duplicate else ""),
                       form=f"adjust_{vid}")
    with right.form(f"count_{vid}", clear_on_submit=True):
        st.markdown("**Physical stock count**")
        counted = st.number_input("Counted on the shelf", min_value=0, value=0, step=1)
        reason = st.text_input("Reason if it differs", placeholder="e.g. 2 missing, probably theft")
        day = st.date_input("Count date", value=date.today(), max_value=date.today(), key=f"count_day_{vid}")
        key = submission_key(f"count_{vid}")
        if st.form_submit_button("Save count"):
            run_action(lambda: inv.record_stock_count(conn, vid, int(counted), day, reason, submission_key=key),
                       lambda r: f"Count saved: records said {r.system_qty}, counted {r.counted_qty}, "
                                 f"difference {r.difference:+d}.", form=f"count_{vid}")

    st.markdown("**Stock history (ledger)**")
    hist = inv.movement_history(conn, vid)
    if hist:
        st.dataframe(pd.DataFrame([{"Date": h["movement_date"], "Type": MOVEMENT_KIND_LABELS.get(h["kind"], h["kind"]),
                                    "Change": h["qty_change"], "Balance": h["balance"], "Reason": h["reason"]}
                                   for h in hist]), hide_index=True, width="stretch")
    else:
        st.caption("No stock records yet. Record opening stock when adding the variant, or do a stock count.")

    st.markdown("**Cost: estimate vs actual**")
    st.write(f"Current estimate (price list, best usable supplier): "
             f"**{format_inr(v['est_unit_cost_incl_gst_paise'])}** per unit incl. GST")
    actual = pur.actual_cost_history(conn, vid)
    if actual:
        st.dataframe(pd.DataFrame([{"Ordered": a["order_date"], "Status": a["status"], "Supplier": a["supplier_name"],
                                    "Qty": a["quantity"], "Actual unit cost incl. GST":
                                    format_inr(a["actual_unit_cost_incl_gst_paise"])} for a in actual]),
                     hide_index=True, width="stretch")
    else:
        st.caption("No purchases recorded yet, so there is no actual cost history.")
