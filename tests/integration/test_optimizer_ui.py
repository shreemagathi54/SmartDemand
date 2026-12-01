"""Stock Optimizer page through Streamlit AppTest (temporary DEMO database)."""

from streamlit.testing.v1 import AppTest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database
from smartshop.services import catalogue_service as cat
from smartshop.services import forecast_service as fs
from smartshop.services import sales_service as sales
from smartshop.services import settings_service as st
from smartshop.services import supplier_service as sup
from tests.unit.services.test_recommendation_service import last_months

PAGE = "app/app_pages/stock_optimizer.py"


def _seed():
    paths = AppPaths.from_env()
    paths.ensure_dirs()
    db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    with open_connection(db) as c:
        vid = cat.create_variant(c, cat.create_product(c, cat.create_category(c, "Pens"), "Gel pen"), "GP-1", "Blue", 0.01,
                                 safety_stock=10)
        sid = sup.create_supplier(c, "Synthetic Supplier")
        sup.add_offer(c, vid, sid, 850, 1800, pack_size=10)
        for m in last_months(12):
            sales.set_monthly_total(c, vid, m, 40)
        st.update_settings(c, storage_capacity_litres=50, default_budget_paise=500_000)
        fs.run_forecast(c)
    return db


def test_page_without_plans(project_root):
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    assert not at.exception, at.exception
    assert any("No purchase plan yet" in i.value for i in at.info)


def test_create_plan_and_override(project_root):
    db = _seed()
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    next(b for b in at.button if b.label == "Create purchase plan").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Plan #1 saved" in s.value for s in at.success)
    table = at.dataframe[0].value
    # lead 0 → cover 1 month: target = 40 + safety 10 = 50; stock 0 → need 50 = 5 packs of 10
    assert table.loc[0, "SKU"] == "GP-1" and table.loc[0, "▲ Recommended packs"] == 5
    next(n for n in at.number_input if n.label == "Owner's number of packs").set_value(3)
    next(t for t in at.text_input if t.label == "Reason (required, kept in history)").input("Cash is tight")
    next(b for b in at.button if b.label == "Save override").click()
    at.run()
    assert not at.exception, at.exception
    with open_connection(db) as c:
        assert c.execute("SELECT override_packs, reason FROM recommendation_override").fetchone()[:] == (3, "Cash is tight")


def test_new_plan_is_the_one_shown(project_root):
    """Found in the browser check: after a second plan the selector kept showing the first one."""
    _seed()
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    for _ in range(2):
        next(b for b in at.button if b.label == "Create purchase plan").click()
        at.run()
    assert not at.exception, at.exception
    assert at.selectbox(key="plan_pick").value == 2
