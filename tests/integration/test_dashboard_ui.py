"""Dashboard page through AppTest: empty state, sample data (DEMO only), KPIs, attention, charts, filters."""

from streamlit.testing.v1 import AppTest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database

PAGE = "app/app_pages/dashboard.py"


def _app(project_root, mode="DEMO"):
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=60)
    at.session_state["data_mode"] = mode
    return at.run()


def test_empty_demo_offers_sample_data_and_loads_it(project_root):
    at = _app(project_root)
    assert not at.exception, at.exception
    assert any("dashboard is not available" in i.value for i in at.info)
    next(b for b in at.button if b.label == "Load sample shop into DEMO").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Sample shop loaded in" in s.value for s in at.success)
    labels = [m.label for m in at.metric]
    assert labels == ["Active items", "Need attention", "Latest forecast", "Latest purchase plan"]
    assert at.metric[0].value == "10"                               # 11 items, 1 temporarily unavailable
    assert at.metric[2].value == "#1"
    attention = at.dataframe[0].value
    assert "BP-BLU-07" in set(attention["SKU"]) and attention.iloc[0]["Status"].endswith("Out of stock")
    assert len(at.get("vega_lite_chart")) == 2                   # sales trend + item chart
    notes = at.dataframe[-1].value
    assert "What to do" in notes.columns and len(notes) > 0


def test_stock_table_search_and_filter(project_root):
    at = _app(project_root)
    next(b for b in at.button if b.label == "Load sample shop into DEMO").click()
    at.run()
    at.text_input(key="dash_stock_search").input("notebook").run()
    assert not at.exception, at.exception
    table = next(d.value for d in at.dataframe if "Category" in d.value.columns)
    assert set(table["SKU"]) == {"NB-172-RL", "NB-100-UR"}
    assert any("Showing 2 of 10 row(s)." in c.value for c in at.caption)


def test_real_mode_never_offers_sample_data(project_root):
    paths = AppPaths.from_env()
    paths.ensure_dirs()
    create_database(paths.db_path(DataMode.REAL), DataMode.REAL, paths)
    at = _app(project_root, "REAL")
    assert not at.exception, at.exception
    assert not any(b.label == "Load sample shop into DEMO" for b in at.button)
    assert any("REAL shop data" in m.value for m in at.markdown)
    with open_connection(paths.db_path(DataMode.REAL)) as c:
        assert c.execute("SELECT COUNT(*) FROM variant").fetchone()[0] == 0
