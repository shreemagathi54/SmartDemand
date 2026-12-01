"""App shell (Phase 8): navigation, mode banner on every page, confirmed mode switching, appearance."""

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from smartshop.ui.components import PAGES
from smartshop.ui.palette import TEXT_SIZES, theme_options

MAIN = "app/main.py"


@pytest.fixture
def restore_appearance():
    yield
    for k, v in theme_options("Dark", "Normal").items():
        st._config.set_option(k, v)


def _main(project_root):
    at = AppTest.from_file(str(project_root / MAIN), default_timeout=30).run()
    assert not at.exception, at.exception
    return at


def _button(at, label):
    return next(b for b in at.sidebar.button if b.label == label)


@pytest.mark.parametrize("file", [p[0] for p in PAGES])
def test_every_page_renders_with_mode_banner(project_root, file):
    at = AppTest.from_file(str(project_root / "app" / "app_pages" / file), default_timeout=30).run()
    assert not at.exception, at.exception
    text = " ".join(m.value for m in at.markdown)
    if file == "scl_lab.py":
        assert "Learning tool" in text and "Does not read or change any shop data" in text
    else:
        assert "DEMO — practice data" in text and "database only" in text
    assert not any("Not implemented yet" in w.value for w in at.warning), "no placeholder pages remain"


@pytest.mark.parametrize("file", [p[0] for p in PAGES])
def test_every_widget_has_a_label(project_root, file):
    at = AppTest.from_file(str(project_root / "app" / "app_pages" / file), default_timeout=30).run()
    widgets = [*at.text_input, *at.number_input, *at.selectbox, *at.multiselect, *at.checkbox, *at.radio,
               *at.text_area, *at.date_input, *at.button, *at.select_slider]
    assert all(str(getattr(w, "label", "")).strip() for w in widgets), [w for w in widgets if not str(w.label).strip()]


def test_sidebar_shows_mode_and_switch_needs_confirmation(project_root):
    at = _main(project_root)
    assert any("DEMO (practice data)" in w.value for w in at.sidebar.warning)
    at.session_state["selected_run"] = 99          # a selection that belongs to the DEMO database
    _button(at, "Switch to REAL shop data…").click()
    at.run()
    go = _button(at, "Switch")
    assert go.disabled, "switch must stay disabled until confirmed"
    assert at.session_state["data_mode"] == "DEMO"
    next(c for c in at.sidebar.checkbox if c.label.startswith("Yes, use REAL")).check()
    at.run()
    _button(at, "Switch").click()
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["data_mode"] == "REAL"
    assert "selected_run" not in at.session_state, "DEMO selections must not carry into REAL"
    assert any("Switched to REAL shop data" in s.value for s in at.success)
    assert any("REAL shop data" in s.value for s in at.sidebar.success)


def test_mode_switch_can_be_cancelled(project_root):
    at = _main(project_root)
    _button(at, "Switch to REAL shop data…").click()
    at.run()
    _button(at, "Cancel").click()
    at.run()
    assert at.session_state["data_mode"] == "DEMO"
    assert any(b.label == "Switch to REAL shop data…" for b in at.sidebar.button)


def test_theme_and_text_size_controls_change_the_live_theme(project_root, restore_appearance):
    at = _main(project_root)
    assert st._config.get_option("theme.base") == "dark"
    assert st._config.get_option("theme.backgroundColor") == "#0E1117"   # full checked palette applied at start
    at.radio(key="ui_theme").set_value("Light").run()
    assert not at.exception, at.exception
    assert st._config.get_option("theme.base") == "light"
    assert st._config.get_option("theme.textColor") == "#14171F"
    at.select_slider(key="ui_text_size").set_value("Extra large").run()
    assert st._config.get_option("theme.baseFontSize") == TEXT_SIZES["Extra large"] == 20


def test_navigation_groups_pages(project_root):
    from smartshop.ui.components import SECTIONS
    files = [f for fs in SECTIONS.values() for f in fs]
    assert sorted(files) == sorted(p[0] for p in PAGES) and len(files) == len(set(files)) == 7
