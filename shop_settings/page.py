"""Shop Settings page: products, suppliers & prices, stock, purchases and shop settings.

Streamlit runs this file as the page; the functions above the last block draw its parts.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from common import ui as state
from common.core import (format_inr, format_percent_bp, LABEL_TO_VARIANT_STATUS, MOVEMENT_KIND_LABELS, parse_percent_bp, parse_rupees, PURCHASE_STATUS_LABELS, variant_status_label, VARIANT_STATUS_LABELS)
from common.ui import confirm_gate, data_kind_legend, page_header, run_action, searchable_table, submission_key
from shop_settings import products as cat
from shop_settings import purchases as pur
from shop_settings import settings
from shop_settings import stock as inv
from shop_settings import suppliers as sup


# ================================================================== products & variants
# Products & variants tab: search, add, edit, change availability, remove safely.

def variant_label(row: dict) -> str:
    return f"{row['sku']} — {row['product_name']} / {row['label']}"


def catalogue_table(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{
        "SKU": r["sku"], "Product": r["product_name"], "Variant": r["label"], "Category": r["category_name"],
        "Availability": variant_status_label(r["status"]), "Stock": r["stock_qty"], "Safety stock": r["safety_stock"],
        "On order": r["on_order_qty"], "Supplier (best)": r["best_supplier"] or "— none usable —",
        "Pack size": r["best_pack_size"], "Est. unit cost incl. GST": format_inr(r["est_unit_cost_incl_gst_paise"]),
        "Storage L/unit": r["storage_litres_per_unit"],
    } for r in rows])


def render_products(conn) -> None:
    st.subheader("Search catalogue")
    c1, c2 = st.columns([2, 1])
    text = c1.text_input("Search by product, variant, SKU or category", key="cat_search")
    shown = c2.multiselect("Availability", list(VARIANT_STATUS_LABELS.values()),
                           default=["Active", "Temporarily Unavailable"], key="cat_status")
    rows = cat.search_variants(conn, text, statuses={LABEL_TO_VARIANT_STATUS[s] for s in shown} or None)
    if rows:
        st.dataframe(catalogue_table(rows), hide_index=True, width="stretch")
        st.caption("Costs are estimates from the supplier price list. Actual paid costs are under Stock → history.")
    else:
        st.info("No matching items. Add a category, a product and a variant below.")

    _add_forms(conn)
    _edit_section(conn)


def _add_forms(conn) -> None:
    categories = cat.list_categories(conn)
    products = cat.list_products(conn)
    with st.expander("Add a category"):
        with st.form("add_category", clear_on_submit=True):
            name = st.text_input("Category name", placeholder="e.g. Notebooks")
            if st.form_submit_button("Add category"):
                run_action(lambda: cat.create_category(conn, name), f"Category '{name.strip()}' added.")
    with st.expander("Add a product"):
        if not categories:
            st.caption("Add a category first.")
        else:
            with st.form("add_product", clear_on_submit=True):
                c = st.selectbox("Category", categories, format_func=lambda r: r["name"])
                name = st.text_input("Product name", placeholder="e.g. Gel pen")
                desc = st.text_input("Description (optional)")
                if st.form_submit_button("Add product"):
                    run_action(lambda: cat.create_product(conn, c["id"], name, desc), f"Product '{name.strip()}' added.")
    with st.expander("Add a variant (the item you actually sell and buy)"):
        if not products:
            st.caption("Add a product first.")
        else:
            with st.form("add_variant", clear_on_submit=True):
                p = st.selectbox("Product", products, format_func=lambda r: f"{r['category_name']} / {r['name']}")
                c1, c2 = st.columns(2)
                sku = c1.text_input("SKU (unique code)", placeholder="e.g. GP-BLU-05")
                label = c2.text_input("Variant", placeholder="e.g. Blue 0.5 mm")
                unit = c1.text_input("Unit", value="piece")
                storage = c2.number_input("Storage per unit (litres)", min_value=0.0, value=0.01, step=0.01, format="%.4f",
                                          help="Length × width × height in cm ÷ 1000")
                safety = c1.number_input("Safety stock (units)", min_value=0, value=0, step=1)
                opening = c2.number_input("Opening stock (units)", min_value=0, value=0, step=1)
                status = st.selectbox("Availability", list(VARIANT_STATUS_LABELS.values()))
                if st.form_submit_button("Add variant"):
                    run_action(lambda: cat.create_variant(conn, p["id"], sku, label, storage, int(safety), unit,
                                                          LABEL_TO_VARIANT_STATUS[status], int(opening)),
                               f"Variant '{sku.strip().upper()}' added.")


def _edit_section(conn) -> None:
    st.subheader("Edit, change availability or remove")
    rows = cat.search_variants(conn)
    if not rows:
        return
    row = st.selectbox("Choose a variant", rows, format_func=variant_label, key="edit_variant_pick")
    vid = row["id"]
    with st.form(f"edit_variant_{vid}"):
        c1, c2 = st.columns(2)
        sku = c1.text_input("SKU", value=row["sku"])
        label = c2.text_input("Variant", value=row["label"])
        unit = c1.text_input("Unit", value=row["unit"])
        storage = c2.number_input("Storage per unit (litres)", min_value=0.0, value=float(row["storage_litres_per_unit"]),
                                  step=0.01, format="%.4f")
        safety = c1.number_input("Safety stock", min_value=0, value=int(row["safety_stock"]), step=1)
        if st.form_submit_button("Save changes"):
            run_action(lambda: cat.update_variant(conn, vid, sku=sku, label=label, unit=unit,
                                                  storage_litres_per_unit=storage, safety_stock=int(safety)),
                       lambda diff: f"Saved: {', '.join(diff) or 'no changes'}.")

    with st.form(f"status_{vid}"):
        current = variant_status_label(row["status"])
        new = st.selectbox("Availability", list(VARIANT_STATUS_LABELS.values()),
                           index=list(VARIANT_STATUS_LABELS.values()).index(current))
        reason = st.text_input("Reason (required unless making Active)")
        sure = st.checkbox("I confirm discontinuing this item (it is no longer forecast or bought)",
                           help="Needed only when choosing Discontinued.")
        if st.form_submit_button("Change availability"):
            if LABEL_TO_VARIANT_STATUS[new] == "DISCONTINUED" and row["status"] != "DISCONTINUED" and not sure:
                st.error("Tick the confirmation box to discontinue the item.")
            else:
                run_action(lambda: cat.set_variant_status(conn, vid, LABEL_TO_VARIANT_STATUS[new], reason),
                           f"{row['sku']} is now {new}.")

    history = cat.history_summary(conn, vid)
    with st.expander("Remove this variant"):
        if history:
            st.info(f"{row['sku']} has history ({sum(history.values())} related records), so it cannot be deleted. "
                    "Set it to **Discontinued** instead — sales and cost records are kept for reports.")
        else:
            st.warning("Permanent deletion. Only possible because this variant has no sales, stock or purchase records.")
            typed = st.text_input(f"Type the SKU {row['sku']} to confirm", key=f"confirm_del_{vid}")
            if st.button("Delete permanently", key=f"del_{vid}", type="primary"):
                run_action(lambda: cat.delete_variant(conn, vid, typed), f"{row['sku']} deleted.")


# ================================================================== suppliers & prices
# Suppliers & price list tab.

def render_suppliers(conn) -> None:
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


# ================================================================== stock
# Stock tab: adjustments with reasons, physical counts, ledger and cost history.

def render_stock(conn) -> None:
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


# ================================================================== purchases & shop settings
# Purchases tab (actual costs) and shop settings tab.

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


# ================================================================== the page
if __name__ == "__main__":
    page_header("Shop Settings", "products, suppliers, stock and purchases")
    data_kind_legend(["estimate"])

    with state.shop_connection() as conn:
        tabs = st.tabs(["Products & variants", "Suppliers & prices", "Stock", "Purchases", "Shop settings"],
                       key="settings_tab", on_change="rerun")       # stay on the same tab after saving
        with tabs[0]:
            render_products(conn)
        with tabs[1]:
            render_suppliers(conn)
        with tabs[2]:
            render_stock(conn)
        with tabs[3]:
            render_purchases(conn)
        with tabs[4]:
            render_settings(conn)
