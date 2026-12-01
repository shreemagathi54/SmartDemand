"""Enforce ARCHITECTURE §1: algorithms and data layers never import Streamlit;
pure algorithm packages never import sqlite3."""

import ast

import pytest

NO_STREAMLIT = ["core", "db", "io", "services", "forecasting", "optimization", "numerics", "reporting", "demo"]
NO_SQLITE = ["core", "forecasting", "optimization", "numerics"]


def _imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module.split(".")[0]


def _files(project_root, pkg):
    return sorted((project_root / "smartshop" / pkg).rglob("*.py"))


@pytest.mark.parametrize("pkg", NO_STREAMLIT)
def test_no_streamlit_below_ui(project_root, pkg):
    bad = [str(f) for f in _files(project_root, pkg) if "streamlit" in _imported_modules(f)]
    assert bad == []


@pytest.mark.parametrize("pkg", NO_SQLITE)
def test_algorithms_do_not_touch_sqlite(project_root, pkg):
    bad = [str(f) for f in _files(project_root, pkg) if "sqlite3" in _imported_modules(f)]
    assert bad == []


def test_core_modules_outside_ui_do_not_import_streamlit(project_root):
    for name in ["__init__.py", "config.py", "preflight.py"]:
        assert "streamlit" not in set(_imported_modules(project_root / "smartshop" / name))


SQL_TOKENS = (".execute(", ".executescript(", "SELECT ", "INSERT INTO", "DELETE FROM", "UPDATE ")


@pytest.mark.parametrize("folder", ["app", "smartshop/ui", "smartshop/services"])
def test_sql_only_in_repositories(project_root, folder):
    """Requirement: changes go through the database layer, not SQL scattered in UI or services."""
    offenders = []
    for f in sorted((project_root / folder).rglob("*.py")):
        code = f.read_text(encoding="utf-8")
        tree = ast.parse(code)
        docstrings = {ast.get_docstring(n, clean=False) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))} - {None}
        for doc in docstrings:
            code = code.replace(doc, "")
        offenders += [f"{f.name}: {t.strip()}" for t in SQL_TOKENS if t in code]
    assert offenders == []


def test_forecasting_does_not_use_interpolation_or_numerics(project_root):
    """Requirement 11 / D-011: interpolation (SCL Lab) is never used as a demand forecaster."""
    for f in _files(project_root, "forecasting"):
        src = f.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("smartshop.numerics"), f.name
            if isinstance(node, ast.Import):
                assert not any(a.name.startswith("smartshop.numerics") for a in node.names), f.name
