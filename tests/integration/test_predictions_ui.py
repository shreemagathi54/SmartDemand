"""Predictions page through Streamlit AppTest (temporary DEMO database)."""

from datetime import date

from streamlit.testing.v1 import AppTest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database
from smartshop.services import catalogue_service as cat
from smartshop.services import sales_service as sales

PAGE = "app/app_pages/predictions.py"


def _seed():
    paths = AppPaths.from_env()
    paths.ensure_dirs()
    db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    today = date.today()
    with open_connection(db) as c:
        vid = cat.create_variant(c, cat.create_product(c, cat.create_category(c, "Notebooks"), "Long notebook"),
                                 "NB-1", "172 pages", 0.4)
        y, m = today.year, today.month
        for k, q in enumerate([52, 48, 55, 60, 58, 63, 61, 95, 70, 66, 64, 69]):
            mm = (y * 12 + m - 1) - 12 + k
            sales.set_monthly_total(c, vid, f"{mm // 12:04d}-{mm % 12 + 1:02d}", q)
    return db


def test_page_renders_without_runs(project_root):
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    assert not at.exception, at.exception
    assert any("No forecast has been run yet." in i.value for i in at.info)


def test_run_forecast_and_show_results(project_root):
    db = _seed()
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    next(b for b in at.button if b.label == "Run forecast now").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Forecast run #1 saved" in s.value for s in at.success)
    table = at.dataframe[0].value
    assert table.loc[0, "Method"] == "MA3" and table.loc[0, "Status"] == "Tested on past months"
    assert any("**Unusual months**" in w.value and "What to do" in w.value for w in at.warning)
    assert at.get("vega_lite_chart"), "item chart shown"
    next(b for b in at.button if b.label == "Re-check this forecast from its saved data").click()
    at.run()
    assert any("identical result" in s.value for s in at.success)
    with open_connection(db) as c:
        assert c.execute("SELECT COUNT(*) FROM forecast_run").fetchone()[0] == 1
