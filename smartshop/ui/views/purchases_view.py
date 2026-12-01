"""Purchases tab (actual costs) and shop settings tab."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from smartshop.core.money import format_inr, parse_percent_bp, parse_rupees
from smartshop.core.statuses import PURCHASE_STATUS_LABELS
from smartshop.services import catalogue_service as cat
from smartshop.services import purchase_service as pur
from smartshop.services import settings_service as settings
from smartshop.services import supplier_service as sup
from smartshop.ui.components import searchable_table
from smartshop.ui.state import run_action, submission_key


def render_purchases(conn) -> None:
    suppliers = sup.list_suppliers(conn, include_inactive=False)
    variants = cat.search_variants(conn, statuses={"ACTIVE", "PAUSED"})
    st.subheader("Record a purchase (actual invoice costs)")
    if not suppliers or not variants:
        st.caption("Needs at least one active supplier and one item.")
    else:
        skus = [v["sku"] for v in variants]
        by_sku = {v["sku"]: v["id"] for v in variants}
        with st.form("new_purchase"):
            s = st.selectbox("Supplier", suppliers, format_func=lambda r: r["name"])
            day = st.date_input("Order date", value=date.today(), max_value=date.today())
            lines = st.data_editor(
                pd.DataFrame({"SKU": pd.Series(dtype="object"), "Quantity": pd.Series(dtype="Int64"),
                              "Unit cost excl. GST (₹)": pd.Series(dtype="object"), "GST %": pd.Series(dtype="object")}),
                num_rows="dynamic", hide_index=True, width="stretch",
                column_config={"SKU": st.column_config.SelectboxColumn(options=skus, required=True)})
            notes = st.text_input("Notes (invoice number etc.)")
            key = submission_key("new_purchase")
            if st.form_submit_button("Save purchase"):
                def save():
                    parsed = []
                    for i, r in enumerate(lines.to_dict("records"), start=1):
                        if not r.get("SKU"):
                            continue
                        parsed.append({"variant_id": by_sku[r["SKU"]], "quantity": r.get("Quantity"),
                                       "actual_unit_cost_paise": parse_rupees(f"Line {i} cost", r.get("Unit cost excl. GST (₹)") or ""),
                                       "gst_rate_bp": parse_percent_bp(f"Line {i} GST", r.get("GST %") or "0")})
                    return pur.create_purchase(conn, s["id"], day, parsed, notes, submission_key=key)
                run_action(save, lambda r: f"Purchase {r.purchase_id} saved." + ("".join(f" ⚠ {w}" for w in r.warnings)),
                           form="new_purchase")

    st.subheader("Purchases")
    purchases = pur.list_purchases(conn)
    if not purchases:
        st.caption("No purchases yet.")
        return
    searchable_table(pd.DataFrame([{"#": p["id"], "Ordered": p["order_date"], "Supplier": p["supplier_name"],
                                    "Status": PURCHASE_STATUS_LABELS[p["status"]], "Received": p["received_date"] or "",
                                    "Lines": p["line_count"], "Total incl. GST (actual)": format_inr(p["total_incl_gst_paise"])}
                                   for p in purchases]), "purchases", filters=["Status", "Supplier"],
                     search_label="Search purchases")
    open_orders = [p for p in purchases if p["status"] == "ORDERED"]
    if open_orders:
        p = st.selectbox("Open order", open_orders, format_func=lambda r: f"#{r['id']} {r['supplier_name']} ({r['order_date']})")
        c1, c2 = st.columns(2)
        with c1.form(f"receive_{p['id']}"):
            rday = st.date_input("Received on", value=date.today(), max_value=date.today())
            sure_rcv = st.checkbox("Yes, the goods arrived — add them to stock (cannot be undone; fix mistakes "
                                   "with a stock adjustment)")
            if st.form_submit_button("Mark received (adds stock)"):
                if not sure_rcv:
                    st.error("Tick the confirmation box to mark the order received.")
                else:
                    run_action(lambda: pur.receive_purchase(conn, p["id"], rday), f"Purchase #{p['id']} received.")
        with c2.form(f"cancel_{p['id']}"):
            reason = st.text_input("Cancellation reason")
            sure_cancel = st.checkbox(f"Yes, cancel order #{p['id']} (cannot be undone)")
            if st.form_submit_button("Cancel order"):
                if not sure_cancel:
                    st.error("Tick the confirmation box to cancel the order.")
                else:
                    run_action(lambda: pur.cancel_purchase(conn, p["id"], reason), f"Purchase #{p['id']} cancelled.")


def render_settings(conn) -> None:
    s = settings.get_settings(conn)
    with st.form("shop_settings"):
        name = st.text_input("Shop name", value=s["shop_name"])
        cap = st.number_input("Total storage capacity (litres, estimate)", min_value=0.0,
                              value=float(s["storage_capacity_litres"]), step=10.0)
        review = st.number_input("Review period (months between purchase decisions)", min_value=1, max_value=6,
                                 value=int(s["review_period_months"]), step=1)
        budget = st.text_input("Default purchase budget (₹)", value=f"{s['default_budget_paise'] / 100:.2f}")
        if st.form_submit_button("Save settings"):
            run_action(lambda: settings.update_settings(conn, shop_name=name, storage_capacity_litres=cap,
                                                        review_period_months=int(review),
                                                        default_budget_paise=parse_rupees("Default budget", budget)),
                       lambda diff: "Settings saved." if diff else "No changes.")
