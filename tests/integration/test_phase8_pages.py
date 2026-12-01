"""Phase 8 page behaviour through AppTest, on the sample DEMO shop: confirmations, search, exports, backups."""

import pytest
from streamlit.testing.v1 import AppTest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database
from smartshop.demo.sample_shop import load_sample_shop

PAGES = "app/app_pages/"


@pytest.fixture
def sample_db():
    paths = AppPaths.from_env()
    paths.ensure_dirs()
    db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    with open_connection(db) as c:
        load_sample_shop(c)
    return db


def _page(project_root, name):
    at = AppTest.from_file(str(project_root / PAGES / name), default_timeout=60).run()
    assert not at.exception, at.exception
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def test_finalise_needs_confirmation(project_root, sample_db):
    at = _page(project_root, "stock_optimizer.py")
    assert _button(at, "Finalise plan").disabled and _button(at, "Discard plan").disabled
    next(c for c in at.checkbox if c.label.startswith("I have checked plan #1")).check()
    at.run()
    _button(at, "Finalise plan").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Plan #1 finalised." in s.value for s in at.success)
    with open_connection(sample_db) as c:
        assert c.execute("SELECT status FROM recommendation_run WHERE id = 1").fetchone()[0] == "FINALISED"


def test_plan_page_shows_kinds_chart_and_filters(project_root, sample_db):
    at = _page(project_root, "stock_optimizer.py")
    table = next(d.value for d in at.dataframe if "▲ Recommended packs" in d.value.columns)
    assert "✎ Owner override" in table.columns and "CR-24" in set(table["SKU"])
    assert at.get("vega_lite_chart")
    at.multiselect(key="plan_lines_f_Result").select(table.loc[table["SKU"] == "CR-24", "Result"].iloc[0]).run()
    filtered = next(d.value for d in at.dataframe if "▲ Recommended packs" in d.value.columns)
    assert "CR-24" in set(filtered["SKU"]) and len(filtered) < len(table)


def test_void_sale_needs_confirmation(project_root, sample_db):
    at = _page(project_root, "sales_data.py")
    at.selectbox(key="corr_variant").select_index(
        next(i for i, o in enumerate(at.selectbox(key="corr_variant").options) if o.startswith("GP-BLU-05"))).run()
    at.selectbox(key="corr_month").select_index(1).run()        # last complete month: the sample has dated sales there
    assert any("Dated sales" in m.value for m in at.markdown)
    with open_connection(sample_db) as c:
        before = c.execute("SELECT COUNT(*) FROM sales_transaction WHERE voided_at IS NULL").fetchone()[0]
    next(t for t in at.text_input if t.label == "Reason (kept in history)").input("Typed twice")
    _button(at, "Void this sale").click()
    at.run()
    assert any("Tick the confirmation box to void this sale." in e.value for e in at.error)
    with open_connection(sample_db) as c:
        assert c.execute("SELECT COUNT(*) FROM sales_transaction WHERE voided_at IS NULL").fetchone()[0] == before


def test_sales_overview_search(project_root, sample_db):
    at = _page(project_root, "sales_data.py")
    at.text_input(key="sales_overview_search").input("notebook").run()
    table = at.dataframe[0].value
    assert len(table) == 2 and all("notebook" in i.lower() for i in table.index)


def test_reports_exports_and_backup(project_root, sample_db):
    at = _page(project_root, "reports.py")
    labels = [b.label for b in at.get("download_button")]
    assert sum(lb.startswith("Download") and lb.endswith("(CSV)") for lb in labels) >= 4   # 3 sales + report table
    assert any(lb.startswith("Download whole report (Excel") for lb in labels)
    assert len(set(labels)) == len(labels), "every download button has its own name"
    _button(at, "Create a backup now").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Backup saved and verified" in s.value for s in at.success)
    paths = AppPaths.from_env()
    assert len(list(paths.backup_dir(DataMode.DEMO).glob("DEMO_*_manual.db"))) == 1
    assert not list(paths.backup_dir(DataMode.REAL).glob("*.db"))


@pytest.mark.parametrize("name", ["dashboard.py", "sales_data.py", "predictions.py", "stock_optimizer.py",
                                  "reports.py", "shop_settings.py"])
def test_tables_need_no_type_repair(project_root, sample_db, name, monkeypatch):
    """Found in the browser check: a column mixing numbers and '—' made Streamlit repair the table at run time."""
    from streamlit import dataframe_util
    repaired = []
    original = dataframe_util.fix_arrow_incompatible_column_types

    def spy(df, *args, **kwargs):
        repaired.append(list(df.columns))
        return original(df, *args, **kwargs)
    monkeypatch.setattr(dataframe_util, "fix_arrow_incompatible_column_types", spy)
    _page(project_root, name)
    assert repaired == [], f"{name}: tables needing type repair: {repaired}"
