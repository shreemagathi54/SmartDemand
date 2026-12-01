"""Shop Settings page: catalogue, suppliers & prices, stock, purchases, shop settings.

Layout only — every change goes through smartshop.services (no SQL here).
"""

import streamlit as st

from smartshop.ui import state
from smartshop.ui.components import data_kind_legend, page_header
from smartshop.ui.views import catalogue_view, inventory_view, purchases_view, suppliers_view

page_header("Shop Settings", "products, suppliers, stock and purchases")
data_kind_legend(["estimate"])

with state.shop_connection() as conn:
    tabs = st.tabs(["Products & variants", "Suppliers & prices", "Stock", "Purchases", "Shop settings"],
                   key="settings_tab", on_change="rerun")       # stay on the same tab after saving
    with tabs[0]:
        catalogue_view.render(conn)
    with tabs[1]:
        suppliers_view.render(conn)
    with tabs[2]:
        inventory_view.render(conn)
    with tabs[3]:
        purchases_view.render_purchases(conn)
    with tabs[4]:
        purchases_view.render_settings(conn)
