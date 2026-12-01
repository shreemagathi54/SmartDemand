"""Dashboard page (Phase 8). Layout only — numbers come from services.dashboard_service (read-only)."""

from smartshop.ui import state
from smartshop.ui.components import page_header
from smartshop.ui.views import dashboard_view

page_header("Dashboard", "stock status, items needing attention, and the latest forecast and purchase plan")
with state.shop_connection() as conn:
    dashboard_view.render(conn)
