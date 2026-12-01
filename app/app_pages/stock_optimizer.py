"""Stock Optimizer page: create, inspect and override purchase plans. Layout only."""

import streamlit as st

from smartshop.ui import state
from smartshop.ui.components import data_kind_legend, page_header
from smartshop.ui.views import optimizer_view

page_header("Stock Optimizer", "purchase recommendations within budget, storage, pack-size and supplier limits")
data_kind_legend(["forecast", "recommendation", "estimate"])

with state.shop_connection() as conn:
    optimizer_view.render_new_plan(conn)
    st.divider()
    optimizer_view.render_plan(conn)
