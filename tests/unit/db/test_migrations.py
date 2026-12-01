"""Versioned migrations: fresh build, upgrade with data preserved, failure rollback, safety checks."""

import shutil

import pytest

from smartshop.config import DataMode
from smartshop.core.errors import MigrationChecksumError, MigrationError, SchemaTooNewError
from smartshop.db import migrate as mig
from smartshop.db.backup import list_backups
from smartshop.db.connection import connect, open_connection
from smartshop.db.database import create_database, open_database

EXPECTED_TABLES = {
    "app_meta", "schema_migration", "shop_settings", "category", "product", "variant", "supplier",
    "supplier_offer", "import_batch", "sales_transaction", "monthly_sales_total", "purchase",
    "purchase_line", "stock_movement", "audit_log", "forecast_run", "forecast_evaluation",
    "forecast_result", "recommendation_run", "recommendation_line", "recommendation_override",
    "stock_count", "forecast_variant", "forecast_input",
}
EXPECTED_VIEWS = {"v_monthly_sales", "v_variant_stock", "v_on_order", "v_recommendation_line"}


def _objects(conn, kind):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = ?", (kind,))}


def _dir_with(tmp_path, *versions, extra=None):
    """Copy selected real migrations (and optionally an extra file) into a temp folder."""
    d = tmp_path / "migs"
    d.mkdir()
    for m in mig.discover():
        if m.version in versions:
            shutil.copy(m.path, d / m.path.name)
    if extra:
        name, sql = extra
        (d / name).write_text(sql, encoding="utf-8")
    return d


def test_discovered_migrations_are_contiguous():
    assert [m.version for m in mig.discover()] == list(range(1, mig.latest_version() + 1))
    assert mig.latest_version() >= 4


def test_fresh_database_has_full_schema(conn):
    assert mig.current_version(conn) == mig.latest_version()
    assert _objects(conn, "table") == EXPECTED_TABLES
    assert _objects(conn, "view") == EXPECTED_VIEWS
    recorded = conn.execute("SELECT version, sha256 FROM schema_migration ORDER BY version").fetchall()
    assert [(r[0], r[1]) for r in recorded] == [(m.version, m.sha256) for m in mig.discover()]


def test_default_settings_row_created(conn):
    row = conn.execute("SELECT * FROM shop_settings").fetchall()
    assert len(row) == 1 and row[0]["review_period_months"] == 1


def test_migrate_is_idempotent(conn):
    assert mig.migrate(conn) == []
    assert mig.current_version(conn) == mig.latest_version()


def test_upgrade_from_v1_preserves_data_and_backs_up_first(tmp_path, paths):
    v1_only = _dir_with(tmp_path, 1)
    db = create_database(tmp_path / "old.db", DataMode.TEST, paths, migrations_dir=v1_only)
    with open_connection(db) as c:
        assert mig.current_version(c) == 1
        c.execute("INSERT INTO category (name) VALUES ('Notebooks')")
        cat = c.execute("SELECT id FROM category").fetchone()[0]
        c.execute("INSERT INTO product (category_id, name) VALUES (?, 'Long notebook')", (cat,))
    backup_dir = tmp_path / "bk"
    with open_database(db, DataMode.TEST, paths, backup_dir=backup_dir) as c:  # real migrations -> latest
        assert mig.current_version(c) == mig.latest_version()
        assert "recommendation_line" in _objects(c, "table")
        assert c.execute("SELECT name FROM product").fetchone()[0] == "Long notebook"
    [backup] = list_backups(backup_dir, DataMode.TEST)
    assert "pre-migration" in backup.name
    with open_connection(backup) as b:  # backup holds the pre-upgrade state
        assert mig.current_version(b) == 1


def test_failed_migration_rolls_back_completely(tmp_path, paths):
    broken = ("0003_broken.sql",
              "CREATE TABLE half_done (id INTEGER PRIMARY KEY) STRICT;\n"
              "INSERT INTO category (name) VALUES ('Added by broken migration');\n"
              "THIS IS NOT SQL;")
    good = _dir_with(tmp_path, 1, 2)
    db = create_database(tmp_path / "shop.db", DataMode.TEST, paths, migrations_dir=good)
    with open_connection(db) as c:
        c.execute("INSERT INTO category (name) VALUES ('Existing')")
    (good / broken[0]).write_text(broken[1], encoding="utf-8")
    with pytest.raises(MigrationError, match="0003_broken.sql failed and was rolled back"):
        with open_database(db, DataMode.TEST, paths, migrations_dir=good, backup_dir=tmp_path / "bk"):
            pass
    with open_connection(db) as c:
        assert mig.current_version(c) == 2
        assert "half_done" not in _objects(c, "table")
        assert [r[0] for r in c.execute("SELECT name FROM category")] == ["Existing"]
        assert c.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] == 2
    assert len(list_backups(tmp_path / "bk", DataMode.TEST)) == 1  # backup was taken before trying


def test_newer_schema_is_refused(conn):
    conn.execute("PRAGMA user_version = 99")
    with pytest.raises(SchemaTooNewError, match="newer app version"):
        mig.migrate(conn)


def test_edited_released_migration_is_detected(tmp_path, paths):
    d = _dir_with(tmp_path, 1, 2)
    db = create_database(tmp_path / "shop.db", DataMode.TEST, paths, migrations_dir=d)
    p = d / "0001_core.sql"
    p.write_text(p.read_text(encoding="utf-8") + "\n-- sneaky edit\n", encoding="utf-8")
    with pytest.raises(MigrationChecksumError, match="must never be edited"):
        with open_database(db, DataMode.TEST, paths, migrations_dir=d):
            pass


@pytest.mark.parametrize("files", [["0001_a.sql", "0003_c.sql"], ["0001_a.sql", "0001_b.sql"], ["1_bad.sql"]])
def test_bad_migration_numbering_rejected(tmp_path, files):
    for f in files:
        (tmp_path / f).write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(MigrationError):
        mig.discover(tmp_path)


def test_create_is_atomic_when_migration_fails(tmp_path, paths):
    d = _dir_with(tmp_path, 1, extra=("0002_bad.sql", "NOT SQL;"))
    target = tmp_path / "new.db"
    with pytest.raises(MigrationError):
        create_database(target, DataMode.TEST, paths, migrations_dir=d)
    assert not target.exists()
    assert not (tmp_path / "new.db.creating").exists()
