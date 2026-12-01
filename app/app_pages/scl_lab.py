"""SCL Methods Lab page (Phase 7). Layout only — the mathematics lives in smartshop.numerics."""

import streamlit as st

from smartshop.ui.components import page_header
from smartshop.ui.views import scl_lab_view

page_header("SCL Methods Lab", "numerical methods step by step: iterative linear solvers, eigenvalues, interpolation",
            uses_shop_data=False)
st.info("Learning tool only: nothing here reads or changes shop data, and these results never feed "
        "forecasts or purchase recommendations.")
scl_lab_view.render()
