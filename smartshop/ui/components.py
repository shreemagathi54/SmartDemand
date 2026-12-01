"""Reusable Streamlit components shared by every page (Phase 8): header, mode banner, legends,
searchable tables, confirmations. Layout only — no business rules here."""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd
import streamlit as st

from smartshop import APP_NAME, __version__
from smartshop.config import DataMode
from smartshop.ui.palette import DATA_KINDS

# Page registry: (file under app/app_pages, title, icon, phase that implemented it, purpose).
PAGES = (
    ("dashboard.py", "Dashboard", ":material/dashboard:", 8, "Stock status, items needing attention and the latest forecast and plan at a glance."),
    ("sales_data.py", "Sales Data", ":material/receipt_long:", 4, "Enter sales manually or import CSV/Excel files with validation."),
    ("predictions.py", "Predictions", ":material/trending_up:", 5, "Three-month demand forecasts with accuracy checks and limitations."),
    ("stock_optimizer.py", "Stock Optimizer", ":material/inventory_2:", 6, "Purchase recommendations within budget, storage and pack-size limits."),
    ("scl_lab.py", "SCL Methods Lab", ":material/functions:", 7, "Step-by-step numerical methods: iterative solvers, eigenvalues, interpolation."),
    ("shop_settings.py", "Shop Settings", ":material/settings:", 3, "Products, variants, suppliers, stock, purchases and shop settings."),
    ("reports.py", "Reports", ":material/description:", 8, "Data exports and manual backups (full shop and academic reports: Phase 9)."),
)
# Sidebar sections (navigation groups) -> page files, in display order.
SECTIONS = {
    "Shop": ["dashboard.py", "sales_data.py", "predictions.py", "stock_optimizer.py", "reports.py"],
    "Setup": ["shop_settings.py"],
    "Learning": ["scl_lab.py"],
}


def app_header() -> None:
    """Sidebar: identity, data-mode control, appearance. Shown on every page by app/main.py."""
    from smartshop.ui.state import mode_controls
    from smartshop.ui.theme import appearance_controls
    st.sidebar.markdown(f"**{APP_NAME}**  \nVersion {__version__}")
    mode_controls()
    appearance_controls()


def page_header(title: str, purpose: str, *, uses_shop_data: bool = True) -> None:
    """Title, one-line purpose and the data-mode banner at the top of the page itself."""
    from smartshop.ui.state import MODE_LABELS, get_mode, show_flash
    st.title(title)
    st.caption(f"{APP_NAME} · {purpose}")
    if uses_shop_data:
        mode = get_mode()
        badge = (":orange-badge[:material/science: DEMO — practice data]" if mode is DataMode.DEMO
                 else ":green-badge[:material/storefront: REAL shop data]")
        st.markdown(f"{badge} &nbsp; Showing records from the **{MODE_LABELS[mode]}** database only.")
    else:
        st.markdown(":blue-badge[:material/school: Learning tool] &nbsp; Does not read or change any shop data.")
    show_flash()


def data_kind_legend(kinds: Sequence[str]) -> None:
    """Explain the kinds of numbers on this page with symbol + words (never colour alone)."""
    parts = [f"{DATA_KINDS[k].symbol} **{DATA_KINDS[k].label}** — {DATA_KINDS[k].meaning}" for k in kinds]
    with st.expander("What the numbers on this page are", icon=":material/info:"):
        st.markdown("\n".join(f"- {p}" for p in parts))


def filter_frame(df: pd.DataFrame, text: str = "", selections: dict[str, Sequence] | None = None) -> pd.DataFrame:
    """Rows whose text contains `text` (any column, case-insensitive) and whose filter columns match (pure)."""
    out = df
    if text and text.strip():
        needle = text.strip().lower()
        mask = out.astype(str).apply(lambda col: col.str.lower().str.contains(needle, regex=False)).any(axis=1)
        out = out[mask]
    for col, chosen in (selections or {}).items():
        if chosen:
            out = out[out[col].astype(str).isin([str(c) for c in chosen])]
    return out


def searchable_table(df: pd.DataFrame, key: str, *, filters: Sequence[str] = (), search_label: str = "Search",
                     download_name: str | None = None, column_config: dict | None = None, height: int | str = "auto") -> pd.DataFrame:
    """Search box + per-column filters + row count + table (+ optional CSV of the filtered rows)."""
    if df.empty:
        st.info("Nothing to show yet.")
        return df
    cols = st.columns([2] + [1] * len(filters)) if filters else [st.container()]
    text = cols[0].text_input(search_label, key=f"{key}_search", placeholder="Type to filter rows…")
    selections = {}
    for i, col in enumerate(filters, start=1):
        options = sorted(df[col].dropna().astype(str).unique().tolist())
        selections[col] = cols[i].multiselect(col, options, key=f"{key}_f_{col}", placeholder="All")
    shown = filter_frame(df, text, selections)
    st.caption(f"Showing {len(shown)} of {len(df)} row(s).")
    st.dataframe(shown, hide_index=True, width="stretch", column_config=column_config, height=height)
    if download_name and not shown.empty:
        st.download_button("Download these rows (CSV)", shown.to_csv(index=False).encode("utf-8-sig"),
                           file_name=download_name, mime="text/csv", key=f"{key}_dl")
    return shown


def confirm_gate(key: str, statement: str, *, typed: str | None = None) -> bool:
    """A confirmation the user must give before a destructive or irreversible button is enabled.

    `typed`: require typing this exact text (for deletions); otherwise a tick box with `statement`.
    """
    if typed is not None:
        value = st.text_input(f"{statement} Type **{typed}** to confirm.", key=f"{key}_typed")
        return value.strip() == typed
    return st.checkbox(statement, key=f"{key}_ok")


def explain_unavailable(what: str, why: str, next_step: str) -> None:
    """Standard message when a result cannot be shown: what, why, and what to do next."""
    st.info(f"**{what} is not available.** {why}  \n**Next step:** {next_step}", icon=":material/help:")


def placeholder_page(title: str, phase: int, purpose: str) -> None:
    """Honest placeholder: says what the page will do and when; shows no fake data."""
    st.title(title)
    st.caption(APP_NAME)
    st.write(purpose)
    st.warning(f"Not implemented yet — planned for Phase {phase}. "
               "This page intentionally shows no sample figures.")
