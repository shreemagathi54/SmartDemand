"""Sales import (preview -> confirm -> save), exports and import history."""

from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from smartshop.core.errors import SmartShopError
from smartshop.services import import_service as imp
from smartshop.services import sales_export as exp
from smartshop.services import sales_service as sales
from smartshop.ui.state import flash


def render_import(conn) -> None:
    kind = st.radio("What does the file contain?", [imp.TX, imp.MT], format_func=imp.KIND_LABELS.get,
                    horizontal=True, key="imp_kind")
    st.caption("Required columns — " + imp.column_guidance(kind))
    t1, t2 = st.columns(2)
    t1.download_button("Download CSV template", imp.template(kind, "csv"), f"template_{kind.lower()}.csv", "text/csv")
    t2.download_button("Download Excel template", imp.template(kind, "xlsx"), f"template_{kind.lower()}.xlsx")

    upload = st.file_uploader("Choose a CSV or Excel (.xlsx) file", type=["csv", "xlsx"], key=f"imp_file_{kind}")
    if upload is None:
        return
    data = upload.getvalue()
    replace = st.checkbox("Replace existing monthly totals for the same months", value=False,
                          disabled=kind != imp.MT, key="imp_replace")
    first = imp.preview_import(conn, kind, upload.name, data, replace_existing_totals=replace)
    cmap = first.column_map
    if first.headers:
        with st.expander("Column mapping", expanded=bool(first.errors and any(i.row_number is None for i in first.errors))):
            options = [None] + first.headers
            for f in imp.FIELDS[kind]:
                current = cmap.get(f.name)
                cmap[f.name] = st.selectbox(f"{f.label}{' *' if f.required else ''}", options,
                                            index=options.index(current) if current in options else 0,
                                            format_func=lambda o: "— not in file —" if o is None else o,
                                            key=f"map_{kind}_{f.name}")
    started = time.perf_counter()
    with st.spinner("Checking every row of the file…"):
        pv = imp.preview_import(conn, kind, upload.name, data, column_map=cmap, replace_existing_totals=replace)
    st.caption(f"Checked {pv.data_rows} row(s) in {time.perf_counter() - started:.2f} s. Nothing is saved yet.")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Data rows in file", pv.data_rows)
    m2.metric("Valid rows", len(pv.rows))
    m3.metric("Errors", len(pv.errors))
    m4.metric("Warnings", len(pv.warnings))
    if pv.issues:
        st.dataframe(pd.DataFrame([{"Row": i.row_number or "(file)", "Severity": i.severity, "Column": i.column,
                                    "Problem": i.message, "Value": i.value} for i in pv.issues]),
                     hide_index=True, width="stretch")
        st.download_button("Download problem report (CSV)", imp.issues_report_csv(pv), "import_problems.csv", "text/csv")
    if pv.rows:
        st.markdown("**Preview of rows that will be saved**" if not pv.errors else
                    "**Valid rows** — nothing is saved until every error is fixed (all-or-nothing)")
        st.dataframe(pd.DataFrame([{"Row": r.row_number, "SKU": r.sku, "Date / month": r.period, "Qty": r.quantity,
                                    "Replaces": r.replaces_quantity} for r in pv.rows[:500]]),
                     hide_index=True, width="stretch")
    if pv.errors:
        st.error("Fix the errors in the file (or the mapping) and upload it again. Nothing has been saved.")
        return
    accept = True
    if pv.warnings:
        accept = st.checkbox(f"I have checked the {len(pv.warnings)} warning(s) and want to import anyway", key="imp_accept")
    if st.button(f"Save {len(pv.rows)} rows", type="primary", disabled=not (pv.can_commit and accept)):
        try:
            with st.spinner(f"Saving {len(pv.rows)} rows in one transaction (all or nothing)…"):
                res = imp.commit_import(conn, kind, upload.name, data, cmap, replace, accept_warnings=accept)
        except SmartShopError as exc:
            st.error(str(exc))
            return
        flash(f"Import #{res.batch_id} saved: {res.inserted} new, {res.replaced} replaced.")
        st.rerun()


def render_export(conn) -> None:
    st.markdown("**Download sales data** (first columns match the import templates, so files can be re-imported)")
    for title, fn in [("Monthly series (what forecasting uses)", exp.export_monthly_series),
                      ("Dated sales", exp.export_transactions), ("Monthly totals", exp.export_monthly_totals)]:
        c1, c2, c3 = st.columns([2, 1, 1])
        c1.write(title)
        for col, fmt in ((c2, "csv"), (c3, "xlsx")):
            name, data = fn(conn, fmt)
            col.download_button(fmt.upper(), data, name, key=f"dl_{name}")
    st.markdown("**Import history**")
    batches = sales.list_import_batches(conn)
    if batches:
        st.dataframe(pd.DataFrame([{"#": b["id"], "When (UTC)": b["created_at"], "Type": imp.KIND_LABELS[b["kind"]],
                                    "File": b["file_name"], "Rows": b["rows_accepted"],
                                    "Fingerprint": b["file_sha256"][:12]} for b in batches]),
                     hide_index=True, width="stretch")
    else:
        st.caption("No imports yet.")
