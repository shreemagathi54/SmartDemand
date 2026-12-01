"""Reports page (Phase 9) through AppTest on the sample DEMO shop: every report, audit search, restore flow."""

import pytest
from streamlit.testing.v1 import AppTest

from smartshop.config import AppPaths, DataMode
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database, open_database
from smartshop.demo.sample_shop import load_sample_shop
from smartshop.services import backup_service as bk
from smartshop.services import inventory_service as inv
from smartshop.services import report_service as rp

PAGE = "app/app_pages/reports.py"


@pytest.fixture
def sample_db():
    paths = AppPaths.from_env()
    paths.ensure_dirs()
    db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    with open_connection(db) as c:
        load_sample_shop(c)
    return db


def _page(project_root):
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=60).run()
    assert not at.exception, at.exception
    return at


@pytest.mark.parametrize("key", list(rp.REPORTS))
def test_every_report_previews_and_offers_downloads(project_root, sample_db, key):
    at = _page(project_root)
    at.selectbox(key="rp_kind").set_value(key).run()
    assert not at.exception, at.exception
    labels = [b.label for b in at.get("download_button")]
    assert any(lb.startswith("Download whole report (Excel") for lb in labels)
    assert any(c.value.startswith("Built from the saved records") for c in at.caption)
    assert at.dataframe, "report tables are previewed"


def test_audit_tab_search(project_root, sample_db):
    with open_connection(sample_db) as c:
        inv.adjust_stock(c, 1, -1, "Water damage")
    at = _page(project_root)
    at.text_input(key="aud_text").input("water damage").run()
    table = next(d.value for d in at.dataframe if "Change" in d.value.columns)
    assert len(table) == 1 and table.iloc[0]["Reason"] == "Water damage"
    assert any(b.label == "Download these entries (Excel)" for b in at.get("download_button"))


def test_restore_through_the_page(project_root, sample_db):
    paths = AppPaths.from_env()
    with open_database(sample_db, DataMode.DEMO, paths) as c:
        info = bk.create_manual_backup(c, paths, DataMode.DEMO)
        inv.adjust_stock(c, 1, -4, "After the backup")
        moves_after = c.execute("SELECT COUNT(*) FROM stock_movement").fetchone()[0]
    at = _page(project_root)
    at.session_state["selected_run"] = 99                           # a selection that may not exist after restore
    go = next(b for b in at.button if b.label == "Restore this backup")
    assert go.disabled
    assert any("Check passed" in s.value for s in at.success)
    next(t for t in at.text_input if t.label == "Type RESTORE to confirm").input("RESTORE").run()
    assert next(b for b in at.button if b.label == "Restore this backup").disabled, "tick box still required"
    next(c for c in at.checkbox if c.label.startswith("I understand that newer")).check().run()
    next(b for b in at.button if b.label == "Restore this backup").click().run()
    assert not at.exception, at.exception
    assert any(f"Restored from {info['file']}" in s.value for s in at.success)
    assert "selected_run" not in at.session_state, "selections are cleared after a restore"
    assert next(t for t in at.text_input if t.label == "Type RESTORE to confirm").value == "", "confirmation reset"
    assert not next(c for c in at.checkbox if c.label.startswith("I understand that newer")).value
    assert next(b for b in at.button if b.label == "Restore this backup").disabled
    assert any("Recovery guidance" in i.value and "restore that file to undo" in i.value for i in at.info)
    with open_connection(sample_db) as c:
        assert c.execute("SELECT COUNT(*) FROM stock_movement").fetchone()[0] == moves_after - 1


def test_damaged_database_can_still_be_restored_from_the_page(project_root, sample_db):
    paths = AppPaths.from_env()
    with open_database(sample_db, DataMode.DEMO, paths) as c:
        bk.create_manual_backup(c, paths, DataMode.DEMO)
    sample_db.write_bytes(b"this is not a database" * 100)
    at = _page(project_root)
    assert any("cannot be read" in e.value for e in at.error)       # other tabs explain the problem…
    assert any("Recovery" in i.value for i in at.info)
    next(t for t in at.text_input if t.label == "Type RESTORE to confirm").input("RESTORE").run()            # …and the restore tab still works
    next(c for c in at.checkbox if c.label.startswith("I understand that newer")).check().run()
    next(b for b in at.button if b.label == "Restore this backup").click().run()
    assert any("Restored from" in s.value for s in at.success)
    with open_connection(sample_db) as c:
        assert c.execute("SELECT COUNT(*) FROM variant").fetchone()[0] == 11
