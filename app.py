r"""Streamlit entry point.

Double-click start_app.bat, or run from the project folder:  .venv\Scripts\python app.py
(a plain `streamlit run app.py` may use another Python on this PC that lacks the app's packages)
This file only sets up the page frame and navigation; no business logic lives here.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the page folders and `common` importable when Streamlit runs this file directly.
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st  # noqa: E402
from streamlit import runtime  # noqa: E402

# Started as a plain script (`python app.py`, or "Run Python File" in an editor)? Start the real app instead:
# opening the folder in a browser or with a simple file server only shows a list of files.
if __name__ == "__main__" and not runtime.exists():
    import subprocess

    raise SystemExit(subprocess.call([
        sys.executable, "-m", "streamlit", "run", str(Path(__file__).resolve()),
        "--server.address", "localhost", "--server.port", "8501", "--browser.gatherUsageStats", "false",
        "--client.toolbarMode", "minimal", "--theme.base", "dark", "--theme.primaryColor", "#2563C9"]))

from common import APP_SHORT_NAME  # noqa: E402
from common.ui import PAGES, SECTIONS, app_header  # noqa: E402
from common.ui import ensure_appearance  # noqa: E402

# An emoji icon: a ":material/…:" page icon is downloaded from the internet, which the offline shop PC cannot reach.
st.set_page_config(page_title=APP_SHORT_NAME, page_icon="📦", layout="wide",
                   initial_sidebar_state="expanded")
ensure_appearance()

# Started with a Python that lacks the app's packages (e.g. a global `streamlit` instead of the project's
# .venv)? Say so plainly instead of letting a page fail later with "No module named …".
from common.preflight import FAIL, check_packages, read_pinned_requirements  # noqa: E402

_missing = [r.name.removeprefix("package ") for r in check_packages(read_pinned_requirements(PROJECT_ROOT / "requirements.txt"))
            if r.status == FAIL]
if _missing:
    st.error(f"This Python ({sys.executable}) is missing: {', '.join(_missing)}.\n\n"
             "Start the app with **start_app.bat**, or from the project folder run:\n\n"
             "`.venv\\Scripts\\python -m streamlit run app.py`", icon=":material/error:")
    st.stop()

from common.ui import shop_has_items  # noqa: E402

_by_file = {file: (title, icon) for file, title, icon, _phase, _purpose in PAGES}
# First start (no items yet): open on Upload data, where the Excel file builds everything else.
_home = "dashboard/page.py" if shop_has_items() else "data_upload/page.py"
navigation = st.navigation({
    section: [st.Page(PROJECT_ROOT / f, url_path=f.split("/")[0], title=_by_file[f][0], icon=_by_file[f][1], default=(f == _home))
              for f in files]
    for section, files in SECTIONS.items()
})
app_header()
navigation.run()
