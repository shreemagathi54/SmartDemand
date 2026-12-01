"""Sales Data page through Streamlit AppTest (temporary DEMO database).

AppTest cannot drive st.file_uploader, so the import workflow is covered by the service tests
(tests/unit/services/test_import_service.py) and by a manual check (PROJECT_STATUS).
"""

from datetime import date

from streamlit.testing.v1 import AppTest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database
from smartshop.services import catalogue_service as cat
from smartshop.services import sales_service as sales

PAGE = "app/app_pages/sales_data.py"


def _seed():
    paths = AppPaths.from_env()
    paths.ensure_dirs()
    db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    with open_connection(db) as c:
        pid = cat.create_product(c, cat.create_category(c, "Pens"), "Gel pen")
        vid = cat.create_variant(c, pid, "GP-BLU-05", "Blue", 0.01)
    return db, vid


def _by_label(widgets, label):
    return next(w for w in widgets if w.label == label)


def test_sales_page_renders_empty(project_root):
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    assert not at.exception, at.exception
    assert [t.label for t in at.tabs] == ["Monthly overview", "Enter sales", "Corrections", "Import", "Export & history"]


def test_enter_dated_sale_then_total_is_blocked_for_that_month(project_root):
    db, vid = _seed()
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    _by_label(at.number_input, "Quantity sold").set_value(4)
    _by_label(at.checkbox, "Also reduce current stock").uncheck()
    _by_label(at.button, "Save sale").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Sale saved for GP-BLU-05" in s.value for s in at.success)
    # the monthly-total panel for the current month now explains why a total is not allowed
    assert any("counted from **1 dated sale(s) = 4**" in w.value for w in at.warning)
    with open_connection(db) as c:
        assert [(r["quantity"], r["source"]) for r in sales.monthly_series(c)] == [(4, "TRANSACTIONS")]


def test_overview_shows_source_marks(project_root):
    db, vid = _seed()
    with open_connection(db) as c:
        sales.set_monthly_total(c, vid, "2026-05", 40, today=date(2026, 10, 12))
        sales.add_transaction(c, vid, "2026-06-03", 3, today=date(2026, 10, 12))
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    assert not at.exception
    table = at.dataframe[0].value
    assert list(table.iloc[0]) == ["40 M", "3 D"]
