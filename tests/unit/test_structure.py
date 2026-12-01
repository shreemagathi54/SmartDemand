"""Smoke tests for the Phase 1 skeleton: layout, packages, config files."""

import importlib
import re

import pytest

from smartshop import APP_NAME, __version__
from smartshop.preflight import REQUIRED_DIRS, read_pinned_requirements

PACKAGES = [
    "smartshop", "smartshop.config", "smartshop.preflight",
    "smartshop.core", "smartshop.db", "smartshop.db.repositories", "smartshop.services",
    "smartshop.forecasting", "smartshop.optimization", "smartshop.numerics",
    "smartshop.reporting", "smartshop.demo", "smartshop.ui",
]


@pytest.mark.parametrize("name", PACKAGES)
def test_package_imports(name):
    importlib.import_module(name)


def test_app_identity():
    assert APP_NAME == "Smart Demand Prediction & Optimization System"
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


def test_required_directories_exist(project_root):
    missing = [d for d in REQUIRED_DIRS if not (project_root / d).is_dir()]
    assert missing == []


def test_entry_point_and_seven_pages_exist(project_root):
    from smartshop.ui.components import PAGES
    assert (project_root / "app" / "main.py").is_file()
    assert len(PAGES) == 7
    for file, *_ in PAGES:
        assert (project_root / "app" / "app_pages" / file).is_file(), file


def test_required_project_files_exist(project_root):
    for f in ["README.md", "requirements.txt", "requirements-dev.txt", "pytest.ini", ".gitignore",
              ".streamlit/config.toml", "scripts/preflight.py", "REQUIREMENTS_SPECIFICATION.md", "ARCHITECTURE.md",
              "ACCEPTANCE_CRITERIA.md", "PROJECT_STATUS.md", "DECISION_LOG.md"]:
        assert (project_root / f).is_file(), f


def test_runtime_requirements_are_exactly_pinned(project_root):
    pins = read_pinned_requirements(project_root / "requirements.txt")
    # altair added in Phase 8 (D-059): already a Streamlit dependency, pinned because charts import it directly.
    assert set(pins) == {"streamlit", "pandas", "numpy", "matplotlib", "openpyxl", "altair"}


def test_gitignore_protects_shop_data_and_secrets(project_root):
    lines = set((project_root / ".gitignore").read_text(encoding="utf-8").splitlines())
    for pattern in ["data/*", "*.db", "*.sqlite", "*.sqlite3", "*.db-journal", "*.db-wal", "*.db-shm",
                    "backups/", "*.log", "logs/", ".streamlit/secrets.toml", ".env", ".venv/", "wheelhouse/"]:
        assert pattern in lines, f".gitignore must contain {pattern!r}"


def test_streamlit_usage_stats_disabled(project_root):
    import tomllib
    cfg = tomllib.loads((project_root / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert cfg["browser"]["gatherUsageStats"] is False
    assert cfg["server"]["address"] == "localhost"


def test_no_legacy_streamlit_pages_folder(project_root):
    """A folder named pages/ beside main.py makes Streamlit show its legacy auto-navigation on deep
    links and run pages without main.py (no mode banner). Found by screenshot in Phase 3."""
    assert not (project_root / "app" / "pages").exists()
