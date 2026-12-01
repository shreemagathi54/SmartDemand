"""Shop Settings page driven through Streamlit's AppTest (in-process, temporary DEMO database)."""

import pytest
from streamlit.testing.v1 import AppTest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import open_connection

PAGE = "app/app_pages/shop_settings.py"


def _by_label(widgets, label):
    matches = [w for w in widgets if w.label == label]
    assert matches, f"no widget labelled {label!r}; have {[w.label for w in widgets]}"
    return matches[0]


def _run(project_root):
    return AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()


def _rows(sql):
    db = AppPaths.from_env().db_path(DataMode.DEMO)
    with open_connection(db) as c:
        return [tuple(r) for r in c.execute(sql)]


def test_page_renders_on_empty_demo_database(project_root):
    at = _run(project_root)
    assert not at.exception, at.exception
    assert at.title[0].value == "Shop Settings"
    assert [t.label for t in at.tabs] == ["Products & variants", "Suppliers & prices", "Stock", "Purchases", "Shop settings"]
    assert AppPaths.from_env().db_path(DataMode.DEMO).is_file()     # created in the temp data folder


def test_add_category_product_variant_through_forms(project_root):
    at = _run(project_root)
    _by_label(at.text_input, "Category name").input("Notebooks")
    _by_label(at.button, "Add category").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Category 'Notebooks' added." in s.value for s in at.success)

    _by_label(at.text_input, "Product name").input("Long notebook")
    _by_label(at.button, "Add product").click()
    at.run()
    assert any("Product 'Long notebook' added." in s.value for s in at.success)

    _by_label(at.text_input, "SKU (unique code)").input("nb-long-172")
    _by_label(at.text_input, "Variant").input("172 pages, ruled")
    _by_label(at.number_input, "Storage per unit (litres)").set_value(0.4)
    _by_label(at.number_input, "Opening stock (units)").set_value(25)
    _by_label(at.button, "Add variant").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Variant 'NB-LONG-172' added." in s.value for s in at.success)
    assert _rows("SELECT sku, label FROM variant") == [("NB-LONG-172", "172 pages, ruled")]
    assert _rows("SELECT SUM(qty_change) FROM stock_movement") == [(25,)]


def test_validation_error_is_shown_not_a_traceback(project_root):
    at = _run(project_root)
    _by_label(at.text_input, "Category name").input("   ")
    _by_label(at.button, "Add category").click()
    at.run()
    assert not at.exception
    assert any("Category name: cannot be blank" in e.value for e in at.error)
    assert _rows("SELECT COUNT(*) FROM category") == [(0,)]


def test_stock_adjustment_requires_reason_in_ui(project_root):
    at = _run(project_root)
    for label, value in [("Category name", "Pens"), ("Product name", "Gel pen")]:
        _by_label(at.text_input, label).input(value)
        _by_label(at.button, "Add category" if label == "Category name" else "Add product").click()
        at.run()
    _by_label(at.text_input, "SKU (unique code)").input("GP-1")
    _by_label(at.text_input, "Variant").input("Blue")
    _by_label(at.number_input, "Opening stock (units)").set_value(10)
    _by_label(at.button, "Add variant").click()
    at.run()

    _by_label(at.number_input, "Change (+ add, − remove)").set_value(-2)
    _by_label(at.button, "Record adjustment").click()
    at.run()
    assert any("Reason" in e.value for e in at.error)
    assert _rows("SELECT SUM(qty_change) FROM stock_movement") == [(10,)]

    _by_label(at.number_input, "Change (+ add, − remove)").set_value(-2)
    _by_label(at.text_input, "Reason (required)").input("Broken nibs")
    _by_label(at.button, "Record adjustment").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Stock is now 8." in s.value for s in at.success)


def test_real_mode_requires_explicit_creation(project_root):
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30)
    at.session_state["data_mode"] = "REAL"
    at.run()
    assert not at.exception
    assert any("No real-shop database exists yet." in i.value for i in at.info)
    assert not AppPaths.from_env().db_path(DataMode.REAL).exists()
    assert _by_label(at.button, "Create real-shop database").disabled


def test_main_app_shows_mode_banner(project_root):
    at = AppTest.from_file(str(project_root / "app" / "main.py"), default_timeout=30).run()
    assert not at.exception
    assert any("DEMO (practice data)" in w.value for w in at.sidebar.warning)
