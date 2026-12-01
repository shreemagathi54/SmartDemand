"""Suppliers & price list tab."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from smartshop.core.money import format_inr, format_percent_bp, parse_percent_bp, parse_rupees
from smartshop.services import catalogue_service as cat
from smartshop.services import supplier_service as sup
from smartshop.ui.components import confirm_gate, searchable_table
from smartshop.ui.state import run_action
from smartshop.ui.views.catalogue_view import variant_label


def render(conn) -> None:
    suppliers = sup.list_suppliers(conn)
    st.subheader("Suppliers")
    if suppliers:
        searchable_table(pd.DataFrame([{"Supplier": s["name"], "Phone": s["phone"], "Active": "Yes" if s["is_active"] else "No",
                                        "Price-list entries": s["offer_count"], "Notes": s["notes"]} for s in suppliers]),
                         "suppliers", filters=["Active"], search_label="Search suppliers")
    with st.expander("Add a supplier"):
        with st.form("add_supplier", clear_on_submit=True):
            name = st.text_input("Supplier name")
            phone = st.text_input("Phone (business)")
            notes = st.text_input("Notes")
            if st.form_submit_button("Add supplier"):
                run_action(lambda: sup.create_supplier(conn, name, phone, notes), f"Supplier '{name.strip()}' added.")
    if suppliers:
        _supplier_status(conn, suppliers)
    st.divider()
    _price_list(conn, [s for s in suppliers if s["is_active"]])


def _supplier_status(conn, suppliers) -> None:
    s = st.selectbox("Choose a supplier", suppliers, format_func=lambda r: r["name"], key="sup_pick")
    with st.form(f"sup_status_{s['id']}"):
        reason = st.text_input("Reason (required to deactivate)")
        label = "Deactivate supplier" if s["is_active"] else "Reactivate supplier"
        if st.form_submit_button(label):
            run_action(lambda: sup.set_supplier_active(conn, s["id"], not s["is_active"], reason), f"{label} — done.")
    with st.expander("Delete supplier"):
        if s["offer_count"]:
            st.info("This supplier has price-list entries or purchases; deactivate it instead (history is kept).")
        else:
            typed = st.text_input(f"Type '{s['name']}' to confirm", key=f"sup_confirm_{s['id']}")
            if st.button("Delete supplier permanently", key=f"sup_del_{s['id']}"):
                run_action(lambda: sup.delete_supplier(conn, s["id"], typed), f"Supplier '{s['name']}' deleted.")


def _price_list(conn, active_suppliers) -> None:
    st.subheader("Price list (estimated costs)")
    variants = cat.search_variants(conn, statuses={"ACTIVE", "PAUSED"})
    if not variants:
        st.caption("Add variants first (Products & variants tab).")
        return
    v = st.selectbox("Item", variants, format_func=variant_label, key="offer_variant_pick")
    offers = sup.offers_for_variant(conn, v["id"])
    if offers:
        st.dataframe(pd.DataFrame([{
            "Supplier": o["supplier_name"], "Unit price": format_inr(o["unit_cost_paise"]),
            "Price basis": "incl. GST" if o["price_includes_gst"] else "excl. GST",
            "GST": format_percent_bp(o["gst_rate_bp"]), "Unit cost incl. GST": format_inr(o["unit_cost_incl_gst_paise"]),
            "Pack size": o["pack_size"], "Min. order (packs)": o["min_order_packs"], "Lead time (days)": o["lead_time_days"],
            "Supplier has stock": "Yes" if o["is_available"] else "No", "Usable": "Yes" if o["is_usable"] else "No",
            "Preferred": "★" if o["is_preferred"] else ""} for o in offers]), hide_index=True, width="stretch")
    if not active_suppliers:
        st.caption("Add an active supplier to record prices.")
        return
    with st.form(f"add_offer_{v['id']}", clear_on_submit=True):
        st.markdown("**Add or update a supplier price**")
        s = st.selectbox("Supplier", active_suppliers, format_func=lambda r: r["name"])
        c1, c2, c3 = st.columns(3)
        cost = c1.text_input("Unit price (₹)", placeholder="8.50")
        gst = c2.text_input("GST % (from invoice)", value="0")
        pack = c3.number_input("Pack size (units)", min_value=1, value=1, step=1)
        min_packs = c1.number_input("Minimum order (packs)", min_value=1, value=1, step=1)
        lead = c2.number_input("Lead time (days)", min_value=0, value=0, step=1)
        available = c3.checkbox("Supplier currently has stock", value=True)
        preferred = st.checkbox("Preferred supplier for this item")
        incl = st.checkbox("This price already includes GST", value=False,
                           help="Untick if GST is added on top of the price (the usual invoice layout).")
        if st.form_submit_button("Save price"):
            existing = next((o for o in offers if o["supplier_id"] == s["id"]), None)

            def save():
                fields = dict(unit_cost_paise=parse_rupees("Unit cost", cost), gst_rate_bp=parse_percent_bp("GST", gst),
                              pack_size=int(pack), min_order_packs=int(min_packs), lead_time_days=int(lead),
                              is_available=available, is_preferred=preferred, price_includes_gst=incl)
                return sup.update_offer(conn, existing["id"], **fields) if existing else \
                    sup.add_offer(conn, v["id"], s["id"], **fields)
            run_action(save, f"Price saved for {v['sku']} from {s['name']}.")
    if offers:
        o = st.selectbox("Remove a price-list entry", offers, format_func=lambda r: r["supplier_name"], key="offer_rm")
        sure = confirm_gate(f"offer_rm_{o['id']}", f"Remove {o['supplier_name']}'s price for this item from the price list.")
        if st.button("Remove entry", key=f"offer_rm_btn_{o['id']}", disabled=not sure):
            run_action(lambda: sup.remove_offer(conn, o["id"]), "Price-list entry removed.")
