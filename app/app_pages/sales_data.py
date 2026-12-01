"""Sales Data page: overview by month and source, entry, corrections, import, export.

Layout only — all rules live in smartshop.services (sales_service, import_service, sales_export).
"""

import streamlit as st

from smartshop.ui import state
from smartshop.ui.components import data_kind_legend, page_header
from smartshop.ui.views import import_view, sales_view

page_header("Sales Data", "one source per item and month: dated sales OR the owner's monthly total")
data_kind_legend(["actual", "owner_total"])

with state.shop_connection() as conn:
    tabs = st.tabs(["Monthly overview", "Enter sales", "Corrections", "Import", "Export & history"],
                   key="sales_tab", on_change="rerun")          # stay on the same tab after saving
    with tabs[0]:
        sales_view.render_overview(conn)
    with tabs[1]:
        sales_view.render_entry(conn)
    with tabs[2]:
        sales_view.render_corrections(conn)
    with tabs[3]:
        import_view.render_import(conn)
    with tabs[4]:
        import_view.render_export(conn)
