"""Reports page (Phases 8–9): reports, exports, audit history, backup and restore. Layout only.

Streamlit runs this file as the page; the functions above the last block draw its parts.
"""

from __future__ import annotations

import time
from datetime import date

import pandas as pd
import streamlit as st

from common import audit as aud
from common import database as backup_db
from common import ui as state
from common.core import SmartShopError
from common.ui import (confirm_gate, explain_unavailable, flash, get_mode, get_paths, MODE_LABELS, page_header, reset_selections)
from predictions import logic as fs
from reports import backup as bk
from reports import logic as render
from reports import logic as rp
from reports.logic import Report, Section
from sales_data import logic as sales
from sales_data import logic as sx
from stock_optimizer import logic as rs


# ================================================================== report screens
# Reports page layout (Phases 8–9): reports with CSV/Excel downloads, sales exports, audit history,
# backup and restore. All content comes from services; this module only lays it out.

COUNT_LABELS = {"variant": "Items", "supplier": "Suppliers", "sales_transaction": "Dated sales",
                "monthly_sales_total": "Monthly totals", "stock_movement": "Stock movements", "purchase": "Purchases",
                "forecast_run": "Forecast runs", "recommendation_run": "Purchase plans", "audit_log": "History entries",
                "created_at": "Database created (UTC)", "last_change": "Last recorded change (UTC)"}


# ---------------------------------------------------------------- helpers
def preview_frame(section: Section) -> pd.DataFrame:
    """Table for display: columns mixing numbers and text are shown as text (no run-time type repair)."""
    df = pd.DataFrame(section.rows, columns=section.headers)
    for col in df.columns:
        kinds = {type(v) for v in df[col] if v is not None}
        if len(kinds) > 1:
            df[col] = df[col].map(lambda v: "" if v is None else str(v))
        elif kinds and next(iter(kinds)).__name__ == "Decimal":
            df[col] = df[col].map(lambda v: None if v is None else float(v))
    return df


def report_downloads(report: Report, key: str) -> None:
    """Excel for the whole report, CSV for one chosen table. Button names say which file they give."""
    stem = render.file_stem(report)
    c1, c2, c3 = st.columns([2, 2, 2])
    c1.download_button(f"Download whole report (Excel, {len(report.sections)} sheets)", render.to_xlsx(report),
                       f"{stem}.xlsx", key=f"{key}_xlsx", type="primary", width="stretch")
    pick = c2.selectbox("Table for CSV", [s.title for s in report.sections], key=f"{key}_csv_pick")
    sec = report.section(pick)
    c3.download_button(f"Download '{pick}' (CSV)", render.to_csv(sec), f"{stem}_{render.file_stem(Report(pick, '', [], []))}.csv",
                       key=f"{key}_csv", width="stretch")


def _run_pick(label: str, runs: list[dict], key: str, fmt) -> int | None:
    if not runs:
        return None
    ids = [r["id"] for r in runs]
    return st.selectbox(label, ids, key=key, format_func=lambda i: fmt(next(r for r in runs if r["id"] == i)))


# ---------------------------------------------------------------- reports tab
def render_reports(conn) -> None:
    mode = get_mode().value
    c1, c2 = st.columns([2, 3])
    key = c1.selectbox("Report", list(rp.REPORTS), format_func=rp.REPORTS.get, key="rp_kind")
    params: dict = {}
    with c2:
        if key in ("forecast",):
            run_id = _run_pick("Forecast run", fs.list_runs(conn), "rp_run",
                               lambda r: f"#{r['id']} · from {r['as_of_month']} · {r['created_at'][:16].replace('T', ' ')} UTC")
            if run_id is None:
                explain_unavailable("This report", "No forecast has been run.", "Run one on **Predictions**.")
                return
            params["run_id"] = run_id
        elif key in ("plan", "unmet"):
            plan_id = _run_pick("Purchase plan", rs.list_plans(conn), "rp_plan",
                                lambda p: f"#{p['id']} · {p['status'].title()} · {p['created_at'][:16].replace('T', ' ')} UTC")
            if plan_id is None:
                explain_unavailable("This report", "No purchase plan exists.", "Create one on **Stock Optimizer**.")
                return
            params["run_id"] = plan_id
        elif key == "sales_summary":
            months = sorted({r["month"] for r in sales.monthly_series(conn)})
            if months:
                a, b = st.columns(2)
                params["month_from"] = a.selectbox("From month", months, index=max(0, len(months) - 12), key="rp_m_from")
                params["month_to"] = b.selectbox("To month", months, index=len(months) - 1, key="rp_m_to")
                if params["month_from"] > params["month_to"]:
                    st.error("'From month' is after 'To month'.")
                    return
        elif key in ("adjustments", "purchase_costs"):
            if st.checkbox("Limit to a date range", key="rp_limit"):
                a, b = st.columns(2)
                params["date_from"] = a.date_input("From", value=date(date.today().year, 1, 1), key="rp_d_from")
                params["date_to"] = b.date_input("To", value=date.today(), key="rp_d_to", max_value=date.today())
                if params["date_from"] > params["date_to"]:
                    st.error("'From' is after 'To'.")
                    return
    started = time.perf_counter()
    try:
        with st.spinner("Collecting the saved records…"):
            report = rp.build(conn, key, mode, **params)
    except SmartShopError as exc:
        st.error(str(exc))
        return
    st.caption(f"Built from the saved records in {time.perf_counter() - started:.2f} s. Every figure is read from "
               f"the **{MODE_LABELS[get_mode()]}** database; nothing is estimated or filled in for this report.")
    report_downloads(report, f"rp_{key}")
    with st.expander("About this report", expanded=False):
        st.table(pd.DataFrame([{"Field": k, "Value": "" if v is None else str(v)} for k, v in report.meta]))
        for d in report.definitions:
            st.markdown(f"- {d}")
    for sec in report.sections:
        st.markdown(f"##### {sec.title} · {len(sec.rows)} row(s)")
        if sec.rows:
            st.dataframe(preview_frame(sec), hide_index=True, width="stretch",
                         height=min(400, 38 + 35 * len(sec.rows)))
        else:
            st.caption("No rows.")
        for n in sec.notes:
            st.caption(n)


# ---------------------------------------------------------------- sales exports (re-importable)
def render_sales_exports(conn) -> None:
    st.caption("Re-importable sales files: the first columns match the import templates on Sales Data.")
    for label, fn, key in [("Monthly sales series", sx.export_monthly_series, "rx_series"),
                           ("Dated sales", sx.export_transactions, "rx_tx"),
                           ("Owner's monthly totals", sx.export_monthly_totals, "rx_mt")]:
        st.markdown(f"**{label}**")
        cols = st.columns(2)
        for col, fmt in zip(cols, ("csv", "xlsx")):
            name, data = fn(conn, fmt)
            col.download_button(f"Download {label.lower()} ({fmt.upper()})", data, name, key=f"{key}_{fmt}",
                                width="stretch")


# ---------------------------------------------------------------- audit history
def render_audit(conn) -> None:
    st.caption("Every important change is recorded when it happens and can never be edited or deleted. "
               "Phone numbers are hidden here.")
    c1, c2 = st.columns([2, 2])
    text = c1.text_input("Search history", key="aud_text", placeholder="SKU, supplier, reason, value…")
    group = c2.selectbox("Type of change", [None, *aud.GROUPS], key="aud_group",
                         format_func=lambda g: "All changes" if g is None else g)
    c3, c4, c5 = st.columns(3)
    use_dates = c3.checkbox("Limit to dates", key="aud_dates")
    d_from = c4.date_input("From", value=date(date.today().year, 1, 1), key="aud_from", disabled=not use_dates)
    d_to = c5.date_input("To", value=date.today(), key="aud_to", disabled=not use_dates)
    try:
        rows = aud.search(conn, text, group, d_from if use_dates else None, d_to if use_dates else None)
    except SmartShopError as exc:
        st.error(str(exc))
        return
    st.caption(f"Showing {len(rows)} entr{'y' if len(rows) == 1 else 'ies'}, newest first (at most 500).")
    if not rows:
        st.info("No history entries match.")
        return
    section = Section("Audit history", ["#", "When (UTC)", "What", "Action", "Change", "Reason"],
                      [[r["id"], r["when_utc"], r["what"], r["action"], r["change"], r["reason"]] for r in rows])
    st.dataframe(preview_frame(section), hide_index=True, width="stretch",
                 column_config={"Change": st.column_config.TextColumn(width="large")})
    report = Report("audit_history", "Audit history", [("Search", text or "—"), ("Type", group or "All changes"),
                                                       ("Data mode", get_mode().value), ("Rows", len(rows))], [section])
    a, b = st.columns(2)
    a.download_button("Download these entries (Excel)", render.to_xlsx(report), "audit_history.xlsx", key="aud_xlsx",
                      width="stretch")
    b.download_button("Download these entries (CSV)", render.to_csv(section), "audit_history.csv", key="aud_csv",
                      width="stretch")


# ---------------------------------------------------------------- backup & restore
def render_backup(conn) -> None:
    mode, paths = get_mode(), get_paths()
    st.markdown(f"**Back up the {MODE_LABELS[mode]} database**")
    st.caption(f"Destination folder: `{paths.backup_dir(mode)}`. The copy is checked (integrity and foreign keys) "
               "before it is given its final name.")
    if st.button("Create a backup now", type="primary", key="rx_backup"):
        try:
            with st.spinner("Copying and verifying the database…"):
                info = bk.create_manual_backup(conn, paths, mode)
        except SmartShopError as exc:
            st.error(f"Backup failed — nothing was saved. {exc}")
        else:
            flash(f"Backup saved and verified: {info['file']} ({info['size_kb']} KB) in {info['folder']}. "
                  f"It contains {info['counts'].get('variant', 0)} items, {info['counts'].get('sales_transaction', 0)} "
                  f"dated sales and {info['counts'].get('monthly_sales_total', 0)} monthly totals.")
            st.rerun()


def render_backup_list() -> None:
    mode, paths = get_mode(), get_paths()
    backups = bk.list_backups(paths, mode)
    if backups:
        st.dataframe(pd.DataFrame([{"Created (local time)": b["created"], "Reason": b["reason"], "Mode": b["mode"],
                                    "Size (KB)": b["size_kb"], "File": b["file"]} for b in backups]),
                     hide_index=True, width="stretch")
    else:
        st.caption("No backups yet for this mode.")


def render_restore() -> None:
    """Never holds a database connection: the file is replaced while nothing has it open."""
    mode, paths = get_mode(), get_paths()
    last = st.session_state.get("last_restore")
    if last:
        st.success(last["message"])
        st.info(f"**Recovery guidance.** {last['guidance']}", icon=":material/healing:")
    st.markdown(f"**Restore the {MODE_LABELS[mode]} database from a backup**")
    st.caption("Only backups of this mode can be restored here. The current database is copied first, so a restore "
               "can itself be undone.")
    source = st.radio("Backup to restore", ["A backup in the list above", "A backup file from this computer"],
                      horizontal=True, key="rs_source")
    path = None
    if source.startswith("A backup in"):
        files = bk.list_backups(paths, mode)
        if not files:
            st.caption("There are no backups in the list yet.")
            return
        pick = st.selectbox("Backup", files, key="rs_pick",
                            format_func=lambda b: f"{b['created']} · {b['reason']} · {b['size_kb']} KB")
        path = paths.backup_dir(mode) / pick["file"]
    else:
        up = st.file_uploader("Backup file (.db)", type=["db"], key="rs_upload")
        if up is None:
            return
        staged = st.session_state.get("rs_staged")
        if not staged or staged[0] != (up.name, up.size):
            try:
                staged = ((up.name, up.size), str(bk.stage_upload(paths, mode, up.name, up.getvalue())))
            except SmartShopError as exc:
                st.error(str(exc))
                return
            st.session_state["rs_staged"] = staged
        from pathlib import Path
        path = Path(staged[1])

    check = bk.check_backup(path, mode)
    current = backup_db.summarize(paths.db_path(mode)) if paths.db_path(mode).exists() else {}
    if check["problems"]:
        for p in check["problems"]:
            st.error(f"This file cannot be restored: {p} Nothing will be changed.")
        return
    st.success(f"Check passed: readable, integrity and foreign keys OK, {mode.value} database, schema "
               f"{check['schema_version']}.")
    st.dataframe(pd.DataFrame([{"Contents": COUNT_LABELS.get(k, k), "In this backup": str(check["counts"].get(k, "")),
                                "In the current database": str(current.get(k, ""))}
                               for k in COUNT_LABELS]), hide_index=True, width="stretch")
    st.warning(f"Restoring replaces the current database with **{path.name}**. Anything entered after that backup was "
               "made will no longer be in the database (it stays in the automatic safety copy).")
    # Fresh widget keys after every restore: the browser keeps a widget's value even when its session key is
    # deleted, and a confirmation must never still be filled in for the next restore (found in the browser).
    n = st.session_state.get("restore_round", 0)
    typed = st.text_input(f"Type {bk.CONFIRM_WORD} to confirm", key=f"rs_typed_{n}")
    sure = confirm_gate(f"rs_sure_{n}", "I understand that newer entries will be replaced by this backup.")
    if st.button("Restore this backup", type="primary", disabled=not (sure and typed.strip() == bk.CONFIRM_WORD),
                 key="rs_go"):
        try:
            with st.spinner("Saving a safety copy, checking and replacing the database…"):
                outcome = bk.restore(paths, mode, path, typed)
        except SmartShopError as exc:
            st.error(f"Restore not done — the current database was left unchanged. {exc}")
            return
        n = st.session_state.get("restore_round", 0)
        reset_selections()                           # selected runs/plans/items may not exist in the restored data
        st.session_state["restore_round"] = n + 1    # new confirmation widgets: they start empty again
        st.session_state["reports_tab"] = "Backup & restore"     # come back to this tab to read the result
        st.session_state["last_restore"] = {
            "message": f"Restored from {outcome.restored_from}. Integrity check passed; schema {outcome.schema_before}"
                       + (f" upgraded to {outcome.schema_after}." if outcome.schema_after != outcome.schema_before
                          else "."),
            "guidance": outcome.guidance}
        st.rerun()


# ================================================================== the page
if __name__ == "__main__":
    page_header("Reports", "reports with CSV and Excel downloads, audit history, backup and restore")

    # key + on_change="rerun": the chosen tab survives reruns (ticking a confirmation must not jump to tab 1).
    t_reports, t_exports, t_audit, t_backup = st.tabs(["Reports", "Sales data exports", "Audit history",
                                                       "Backup & restore"], key="reports_tab", on_change="rerun")
    with t_backup:
        restore_area = st.container()
        with restore_area:
            render_restore()
        st.divider()
        render_backup_list()

    with state.shop_connection() as conn:
        with t_backup:
            st.divider()
            render_backup(conn)
        with t_reports:
            render_reports(conn)
        with t_exports:
            render_sales_exports(conn)
        with t_audit:
            render_audit(conn)
