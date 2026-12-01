"""SCL Methods Lab page layout (Phase 7). All mathematics lives in smartshop.numerics; this module only
collects text input, calls numerics.lab.run() and lays out the MethodResult it returns."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from smartshop.numerics import lab
from smartshop.reporting import render as report_files
from smartshop.reporting.scl_report import scl_report
from smartshop.numerics.result import COMPUTED, CONVERGED, FAILED, MethodResult, format_cell

GROUPS = ("Linear systems", "Eigenvalues", "Interpolation")
FIELD_LABELS = {
    "A": ("Matrix A", "One row per line, or rows separated by ';'. Example: 4 1 2; 3 5 1; 1 1 3"),
    "b": ("Vector b", "Numbers separated by spaces or commas."),
    "x0": ("Starting vector x0", "Leave blank for the default (zeros for Ax = b, ones for eigenvalues)."),
    "shift": ("Shift σ", "The method finds the eigenvalue closest to σ (σ = 0: smallest in magnitude)."),
    "tolerance": ("Tolerance", "Stop when the change between iterations is below this, e.g. 0.0001."),
    "max_iterations": ("Maximum iterations", "Safety limit: the method stops here even if not converged."),
    "x": ("x values", "Distinct x values separated by spaces or commas."),
    "y": ("y values", "One y value for each x."),
    "at": ("Interpolate at x =", "The x where P(x) is wanted."),
}
TEXT_AREA_FIELDS = {"A"}


def _key(method: str, name: str) -> str:
    return f"scl_{method}_{name}"


def table_frame(result: MethodResult) -> pd.DataFrame:
    """Iteration / difference table as text, rounded by the shared policy in numerics.result.format_cell."""
    rows = [[format_cell(result, c, v) for c, v in zip(result.table_columns, row)] for row in result.table]
    return pd.DataFrame(rows, columns=result.table_columns)


def render_selector() -> tuple[str, str]:
    group = st.radio("Topic", GROUPS, horizontal=True, key="scl_group")
    codes = [m.code for m in lab.METHODS.values() if m.group == group]
    method = st.selectbox("Method", codes, format_func=lambda c: lab.METHODS[c].label, key=f"scl_method_{group}")
    mode = st.radio("Mode", ("Quick", "Guided"), horizontal=True, key="scl_mode",
                    help="Quick: answer and summary. Guided: formula, substituted values, every iteration, "
                         "stopping criterion and convergence status.")
    return method, mode


def render_about(method: str) -> None:
    info = lab.METHODS[method]
    with st.expander("About this method — purpose, when it converges, limitations"):
        st.markdown(f"**Purpose.** {info.purpose}\n\n**Converges when.** {info.converges_when}\n\n"
                    f"**Limitations.** {info.limitations}")
        if method in ("JACOBI_LINEAR", "JACOBI_EIGEN"):
            st.caption("Two different 'Jacobi' methods: the Jacobi *iterative* method solves Ax = b; the Jacobi "
                       "*rotation* method finds eigenvalues of a symmetric matrix.")


def _status_box(r: MethodResult) -> None:
    text = r.summary if r.summary.startswith(r.status) else f"{r.status} — {r.summary}"
    if r.status in (CONVERGED, COMPUTED):
        st.success(text)
    elif r.status == FAILED:
        st.error(text)
    else:                                                        # NOT_CONVERGED / DIVERGED: no answer is shown
        st.warning(text)


def render_result(r: MethodResult, mode: str) -> None:
    st.subheader("Result")
    _status_box(r)
    if r.ok and r.display:
        st.metric("Answer (rounded to the precision the method supports)", r.display)
    for w in r.warnings:
        st.warning(w)
    if r.stopping_criterion:
        st.caption(f"Stopping criterion: {r.stopping_criterion}. "
                   + (f"Stopped because: {r.stop_reason}." if r.stop_reason and r.status != FAILED else ""))
    if mode == "Quick":
        if r.inputs:
            with st.expander("Inputs used"):
                st.json(r.inputs)
        return
    st.subheader("Step by step")
    if not r.steps:
        st.info("No steps: the method could not start. Fix the input described above and calculate again.")
    for i, s in enumerate(r.steps, start=1):
        st.markdown(f"**{i}. {s.title}**")
        if s.formula:
            st.code(s.formula, language=None)
        if s.substitution:
            st.code(s.substitution, language=None)
        if s.result:
            st.markdown(f"→ {s.result}")
    if r.table:
        st.subheader("Iteration table" if r.status != COMPUTED else "Difference table")
        st.dataframe(table_frame(r), hide_index=True, width="stretch")
        if r.status != COMPUTED:
            st.caption(f"The table shows {min(12, r.decimals + 2)} decimals (2 more than the answer) so small changes "
                       f"are visible; the answer is rounded to {r.decimals} decimals, matching the tolerance.")


def render() -> None:
    method, mode = render_selector()
    render_about(method)
    with st.form(key=f"scl_form_{method}", border=True):
        params = render_inputs_form(method)
        submitted = st.form_submit_button("Calculate", type="primary")
    if st.button("Load the worked example again", key=_key(method, "reset")):
        for name in lab.METHODS[method].inputs:
            st.session_state.pop(_key(method, name), None)
        st.session_state.pop("scl_result", None)
        st.rerun()
    if submitted:
        st.session_state["scl_result"] = (method, lab.run(method, params), dict(params))
    stored = st.session_state.get("scl_result")
    if stored and stored[0] == method:
        render_result(stored[1], mode)
        render_report_downloads(stored[1], stored[2] if len(stored) > 2 else {})
    else:
        st.info("Edit the inputs (a worked example is filled in) and press Calculate.")


def render_report_downloads(r: MethodResult, entered: dict) -> None:
    """Calculation report of exactly the result shown above (no recalculation)."""
    report = scl_report(r, entered)
    stem = report_files.file_stem(report)
    st.markdown("**Calculation report**")
    st.caption("Inputs, formulas, substituted values, every step, the iteration table (rounded and full precision), "
               "the answer and the stopping/convergence information — for a record or an assignment.")
    c1, c2, c3 = st.columns(3)
    c1.download_button("Download calculation report (Excel)", report_files.to_xlsx(report), f"{stem}.xlsx",
                       key="scl_dl_xlsx", type="primary", width="stretch")
    c2.download_button("Download steps (CSV)", report_files.to_csv(report.section("Steps")), f"{stem}_steps.csv",
                       key="scl_dl_steps", width="stretch")
    if r.table:
        c3.download_button("Download full-precision table (CSV)", report_files.to_csv(report.section("Table (full precision)")),
                           f"{stem}_table.csv", key="scl_dl_table", width="stretch")


def render_inputs_form(method: str) -> dict:
    """Inputs inside a form: nothing is calculated until the user presses Calculate."""
    example = lab.EXAMPLES[method]
    params = {}
    for name in lab.METHODS[method].inputs:
        label, help_text = FIELD_LABELS[name]
        default = example.get(name, "")
        key = _key(method, name)
        if name in TEXT_AREA_FIELDS:
            params[name] = st.text_area(label, value=str(default).replace("; ", "\n"), help=help_text, key=key,
                                        height=110)
        elif name == "max_iterations":
            params[name] = st.number_input(label, min_value=1, max_value=10_000, value=int(default), step=1,
                                           help=help_text, key=key)
        else:
            params[name] = st.text_input(label, value=f"{default:g}" if isinstance(default, float) else str(default),
                                         help=help_text, key=key)
    return params
