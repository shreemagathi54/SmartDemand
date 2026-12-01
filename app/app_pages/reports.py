"""Reports page (Phases 8–9): reports, exports, audit history, backup and restore. Layout only.

The Backup & restore tab is filled first and its restore part never opens the database, so a damaged
database can still be replaced from a backup even when the other tabs cannot open it.
"""

import streamlit as st

from smartshop.ui import state
from smartshop.ui.components import page_header
from smartshop.ui.views import reports_view

page_header("Reports", "reports with CSV and Excel downloads, audit history, backup and restore")

# key + on_change="rerun": the chosen tab survives reruns (ticking a confirmation must not jump to tab 1).
t_reports, t_exports, t_audit, t_backup = st.tabs(["Reports", "Sales data exports", "Audit history",
                                                   "Backup & restore"], key="reports_tab", on_change="rerun")
with t_backup:
    restore_area = st.container()
    with restore_area:
        reports_view.render_restore()
    st.divider()
    reports_view.render_backup_list()

with state.shop_connection() as conn:
    with t_backup:
        st.divider()
        reports_view.render_backup(conn)
    with t_reports:
        reports_view.render_reports(conn)
    with t_exports:
        reports_view.render_sales_exports(conn)
    with t_audit:
        reports_view.render_audit(conn)
