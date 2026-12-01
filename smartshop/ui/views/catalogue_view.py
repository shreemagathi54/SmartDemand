"""Products & variants tab: search, add, edit, change availability, remove safely."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from smartshop.core.money import format_inr
from smartshop.core.statuses import LABEL_TO_VARIANT_STATUS, VARIANT_STATUS_LABELS, variant_status_label
from smartshop.services import catalogue_service as cat
from smartshop.ui.state import run_action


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


def render(conn) -> None:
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
