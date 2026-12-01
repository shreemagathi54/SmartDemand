"""Predictions page: run and inspect forecasts. Layout only — logic in forecast_service."""

import streamlit as st

from smartshop.ui import state
from smartshop.ui.components import data_kind_legend, page_header
from smartshop.ui.views import forecast_view

page_header("Predictions", "3-month demand forecasts, tested on past months. Forecasts are estimates, not guarantees.")
data_kind_legend(["actual", "owner_total", "forecast"])

with state.shop_connection() as conn:
    forecast_view.render_run(conn)
    st.divider()
    forecast_view.render_results(conn)
