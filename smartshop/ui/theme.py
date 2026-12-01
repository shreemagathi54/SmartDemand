"""Theme and text-size controls (D-056).

Streamlit has no public API to change the theme while the app runs. The documented `theme.*` config
options are set through `st._config.set_option` and the page is rerun; Streamlit then re-sends the theme,
so every widget, table and chart switches (verified in a real browser). This is the only private API
used in the project; it is isolated here, Streamlit is pinned, and if it ever fails the app keeps its
start-up theme and says so instead of crashing.

The config is per server process. This is a single-user, single-PC app (D-001), so one browser's choice
applying to the whole app is acceptable. A new browser tab starts from the current choice.
"""

from __future__ import annotations

import streamlit as st

from smartshop.ui.palette import DEFAULT_TEXT_SIZE, PALETTES, TEXT_SIZES, THEMES, theme_options


def current_appearance() -> tuple[str, str]:
    """(theme, text size) read from the live config, so all sessions agree."""
    try:
        base = st._config.get_option("theme.base")
        size = st._config.get_option("theme.baseFontSize")
    except Exception:                                    # pragma: no cover - private API changed
        return "Dark", DEFAULT_TEXT_SIZE
    theme = "Light" if base == "light" else "Dark"
    label = next((k for k, v in TEXT_SIZES.items() if v == size), DEFAULT_TEXT_SIZE)
    return theme, label


def apply_appearance(theme: str, text_size: str) -> bool:
    """Set the theme options; return True when something changed (the caller reruns)."""
    if theme not in PALETTES or text_size not in TEXT_SIZES:
        raise ValueError("unknown theme or text size")
    changed = False
    try:
        for key, value in theme_options(theme, text_size).items():
            if st._config.get_option(key) != value:
                st._config.set_option(key, value)
                if st._config.get_option(key) != value:      # did not take effect: never loop on reruns
                    raise RuntimeError(key)
                changed = True
    except Exception:                                    # private API changed or refused the value
        st.sidebar.caption("Appearance could not be changed in this Streamlit version; the start-up theme is used.")
        return False
    return changed


def ensure_appearance() -> None:
    """At start-up the config may hold only the base theme: apply the full checked palette once."""
    theme, size = current_appearance()
    if apply_appearance(theme, size):
        st.rerun()


def appearance_controls() -> None:
    theme, size = current_appearance()
    with st.sidebar.expander("Appearance", icon=":material/contrast:"):
        new_theme = st.radio("Theme", THEMES, index=THEMES.index(theme), horizontal=True, key="ui_theme")
        sizes = list(TEXT_SIZES)
        new_size = st.select_slider("Text size", sizes, value=size, key="ui_text_size",
                                    help="Changes the size of all text, tables and inputs.")
        if (new_theme, new_size) != (theme, size) and apply_appearance(new_theme, new_size):
            st.rerun()
