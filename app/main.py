"""Streamlit entry point.

Run from the project folder:  streamlit run app/main.py
This file only sets up the page frame and navigation; no business logic lives here.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the `smartshop` package importable when Streamlit runs this file directly.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st  # noqa: E402

from smartshop import APP_SHORT_NAME  # noqa: E402
from smartshop.ui.components import PAGES, SECTIONS, app_header  # noqa: E402
from smartshop.ui.theme import ensure_appearance  # noqa: E402

# Local icon file: a ":material/…:" page icon is downloaded from the internet, which the offline shop PC cannot reach.
st.set_page_config(page_title=APP_SHORT_NAME, page_icon=str(Path(__file__).resolve().parent / "assets" / "favicon.png"), layout="wide",
                   initial_sidebar_state="expanded")
ensure_appearance()

PAGES_DIR = Path(__file__).resolve().parent / "app_pages"  # not "pages/": that name triggers Streamlit's legacy auto-navigation
_by_file = {file: (title, icon) for file, title, icon, _phase, _purpose in PAGES}
navigation = st.navigation({
    section: [st.Page(PAGES_DIR / f, title=_by_file[f][0], icon=_by_file[f][1], default=(f == "dashboard.py"))
              for f in files]
    for section, files in SECTIONS.items()
})
app_header()
navigation.run()
