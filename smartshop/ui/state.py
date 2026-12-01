"""Per-browser-session UI state: paths, data mode, database connection, one-time form keys.

State lives in st.session_state (one per browser session), never in module globals (D-028).
A connection is opened per script run and always closed at the end of it.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

import streamlit as st

from smartshop.config import AppPaths, DataMode
from smartshop.core.errors import DatabaseError, SmartShopError
from smartshop.db.database import create_database, open_database

T = TypeVar("T")
MODE_LABELS = {DataMode.DEMO: "DEMO (practice data)", DataMode.REAL: "REAL shop data"}


def get_paths() -> AppPaths:
    if "app_paths" not in st.session_state:
        st.session_state["app_paths"] = AppPaths.from_env()
    return st.session_state["app_paths"]


def get_mode() -> DataMode:
    return DataMode(st.session_state.setdefault("data_mode", DataMode.DEMO.value))


# Session keys that survive a mode switch. Everything else (selected runs, plans, items, form drafts,
# manual method choices) refers to records of ONE database and is cleared when the mode changes (D-057).
APP_LEVEL_KEYS = {"app_paths", "data_mode", "flash_messages", "ui_theme", "ui_text_size"}
MODE_NOTE = {DataMode.DEMO: "Practice data only. Nothing here affects the real shop.",
             DataMode.REAL: "The shop's own records. Changes are saved to the real-shop database."}


def reset_selections() -> None:
    """Forget every selection that refers to records of the current database (mode switch, restore)."""
    for key in [k for k in st.session_state if k not in APP_LEVEL_KEYS]:
        del st.session_state[key]


def switch_mode(target: DataMode) -> None:
    """Change the active database explicitly and forget every selection that belongs to the old one."""
    reset_selections()
    st.session_state["data_mode"] = target.value
    flash(f"Switched to {MODE_LABELS[target]}. Selections made in the previous mode were cleared; "
          "the two databases are never mixed.")


def mode_controls() -> None:
    """Sidebar: the active mode, and a separate, confirmed control to change it (never silent)."""
    current = get_mode()
    other = DataMode.REAL if current is DataMode.DEMO else DataMode.DEMO
    st.sidebar.markdown("**Data mode**")
    (st.sidebar.warning if current is DataMode.DEMO else st.sidebar.success)(
        f"**{MODE_LABELS[current]}** — {MODE_NOTE[current]}", icon=":material/science:" if current is DataMode.DEMO
        else ":material/storefront:")
    pending = st.session_state.get("mode_switch_pending")
    if pending != other.value:
        if st.sidebar.button(f"Switch to {MODE_LABELS[other]}…", key="mode_switch_start", width="stretch"):
            st.session_state["mode_switch_pending"] = other.value
            st.rerun()
        return
    st.sidebar.info(f"Switch from **{MODE_LABELS[current]}** to **{MODE_LABELS[other]}**? "
                    "Pages will then show and change only that database's records.")
    sure = st.sidebar.checkbox(f"Yes, use {MODE_LABELS[other]}", key="mode_switch_sure")
    c1, c2 = st.sidebar.columns(2)
    if c1.button("Switch", key="mode_switch_go", type="primary", disabled=not sure):
        switch_mode(other)
        st.rerun()
    if c2.button("Cancel", key="mode_switch_cancel"):
        st.session_state.pop("mode_switch_pending", None)
        st.session_state.pop("mode_switch_sure", None)
        st.rerun()


@contextmanager
def shop_connection() -> Iterator[Any]:
    """Open the active mode's database for this run; create DEMO automatically, REAL only on request."""
    paths, mode = get_paths(), get_mode()
    db_path = paths.db_path(mode)
    try:
        if not db_path.exists():
            if mode is DataMode.DEMO:
                paths.ensure_dirs()
                create_database(db_path, DataMode.DEMO, paths)
            else:
                _real_setup(paths, db_path)
                st.stop()
        with open_database(db_path, mode, paths) as conn:
            yield conn
    except DatabaseError as exc:
        st.error(f"Database problem: {exc}", icon=":material/error:")
        st.info("**Recovery:** open **Reports → Backup & restore** and restore the most recent backup. A copy of the "
                "current file is kept automatically before anything is replaced.", icon=":material/healing:")
        st.stop()


def _real_setup(paths: AppPaths, db_path) -> None:
    st.info("No real-shop database exists yet.")
    sure = st.checkbox("I want to create an empty database for my real shop records.", key="real_create_ok")
    if st.button("Create real-shop database", disabled=not sure, type="primary"):
        paths.ensure_dirs()
        create_database(db_path, DataMode.REAL, paths)
        st.rerun()


def submission_key(form: str) -> str:
    """One-time key for a form; a double-submitted form reuses it, so the change applies once."""
    return st.session_state.setdefault(f"submission_{form}", uuid.uuid4().hex)


def rotate_submission_key(form: str) -> None:
    st.session_state[f"submission_{form}"] = uuid.uuid4().hex


def flash(message: str) -> None:
    st.session_state.setdefault("flash_messages", []).append(message)


def show_flash() -> None:
    for message in st.session_state.pop("flash_messages", []):
        st.success(message)


def run_action(action: Callable[[], T], success: str | Callable[[T], str], form: str | None = None) -> T | None:
    """Run a service call; show a readable error instead of a traceback; refresh on success."""
    try:
        result = action()
    except SmartShopError as exc:
        st.error(str(exc))
        return None
    flash(success(result) if callable(success) else success)
    if form:
        rotate_submission_key(form)
    st.rerun()
    return result  # pragma: no cover (st.rerun interrupts)
