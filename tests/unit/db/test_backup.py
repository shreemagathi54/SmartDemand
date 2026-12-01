"""Backup and restore foundations."""

import hashlib
import os
import time

import pytest

from smartshop.config import DataMode
from smartshop.core.errors import BackupError, RestoreError
from smartshop.db import backup as bk
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database, open_database
from smartshop.db.migrate import current_version, latest_version
from tests.unit.db.test_migrations import _dir_with


def _categories(path):
    with open_connection(path) as c:
        return [r[0] for r in c.execute("SELECT name FROM category ORDER BY id")]


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_backup_is_verified_named_and_consistent(conn, tmp_path):
    conn.execute("INSERT INTO category (name) VALUES ('Pens')")
    path = bk.create_backup(conn, tmp_path / "bk", DataMode.TEST, reason="manual")
    assert path.name.startswith("TEST_") and path.name.endswith("_manual.db")
    info = bk.inspect_backup(path)
    assert (info.integrity, info.mode, info.schema_version) == ("ok", "TEST", latest_version())
    assert _categories(path) == ["Pens"]


def test_backup_while_transaction_open_contains_only_committed_data(conn, tmp_path):
    conn.execute("INSERT INTO category (name) VALUES ('Committed')")
    other_conn_path = tmp_path / "bk"
    conn.execute("BEGIN")
    conn.execute("INSERT INTO category (name) VALUES ('Uncommitted')")
    from smartshop.db.connection import connect
    reader = connect(conn.execute("PRAGMA database_list").fetchone()["file"])
    try:
        path = bk.create_backup(reader, other_conn_path, DataMode.TEST)
    finally:
        reader.close()
        conn.execute("ROLLBACK")
    assert _categories(path) == ["Committed"]


def test_invalid_reason_rejected(conn, tmp_path):
    with pytest.raises(BackupError):
        bk.create_backup(conn, tmp_path, DataMode.TEST, reason="../../evil")


def test_retention_prunes_only_old_automatic_backups(conn, tmp_path):
    d = tmp_path / "bk"
    manual = bk.create_backup(conn, d, DataMode.TEST, reason="manual")
    for _ in range(5):
        bk.create_backup(conn, d, DataMode.TEST, reason="pre-import")
    removed = bk.prune_backups(d, DataMode.TEST, keep=2)
    remaining = bk.list_backups(d, DataMode.TEST)
    assert len(removed) == 3
    assert manual in remaining and len(remaining) == 3


def test_retention_default_keeps_the_newest_10_automatic_backups(conn, tmp_path):
    from smartshop.config import BACKUP_RETENTION
    assert BACKUP_RETENTION == 10
    d = tmp_path / "bk"
    manual = bk.create_backup(conn, d, DataMode.TEST, reason="manual")
    autos = [bk.create_backup(conn, d, DataMode.TEST, reason="pre-import") for _ in range(12)]
    # every automatic backup prunes with the default retention as it is created
    assert set(bk.list_backups(d, DataMode.TEST)) == {manual, *autos[2:]}, "the two oldest automatic ones went"
    assert not autos[0].exists() and not autos[1].exists() and manual.exists()
    assert bk.prune_backups(d, DataMode.TEST) == [], "nothing left to prune at the default"


def test_list_backups_ignores_other_modes_and_foreign_files(conn, tmp_path):
    d = tmp_path / "bk"
    mine = bk.create_backup(conn, d, DataMode.TEST)
    (d / "REAL_20260101-000000-000000_manual.db").write_bytes(b"")
    (d / "notes.txt").write_text("hello")
    assert bk.list_backups(d, DataMode.TEST) == [mine]


def test_restore_round_trip_with_safety_copy(test_db, tmp_path):
    with open_connection(test_db) as c:
        c.execute("INSERT INTO category (name) VALUES ('Original')")
        good = bk.create_backup(c, tmp_path / "bk", DataMode.TEST)
        c.execute("INSERT INTO category (name) VALUES ('Added later by mistake')")
    result = bk.restore_backup(good, test_db, DataMode.TEST, safety_dir=tmp_path / "safety")
    assert _categories(test_db) == ["Original"]
    assert result.safety_copy is not None and "pre-restore" in result.safety_copy.name
    assert _categories(result.safety_copy) == ["Original", "Added later by mistake"]  # nothing lost


def test_corrupt_backup_rejected_and_target_untouched(test_db, tmp_path):
    corrupt = tmp_path / "TEST_20260101-000000-000000_manual.db"
    corrupt.write_bytes(b"this is not a database" * 200)
    before = _sha(test_db)
    with pytest.raises(RestoreError, match="damaged"):
        bk.restore_backup(corrupt, test_db, DataMode.TEST, safety_dir=tmp_path / "safety")
    assert _sha(test_db) == before
    assert not (tmp_path / "safety").exists()  # rejected before any file was written


def test_truncated_backup_rejected(test_db, tmp_path):
    with open_connection(test_db) as c:
        good = bk.create_backup(c, tmp_path / "bk", DataMode.TEST)
    data = good.read_bytes()
    good.write_bytes(data[: len(data) // 2])
    with pytest.raises(RestoreError):
        bk.restore_backup(good, test_db, DataMode.TEST, safety_dir=tmp_path / "safety")


def test_wrong_mode_backup_rejected(paths, tmp_path):
    demo = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    real = create_database(paths.db_path(DataMode.REAL), DataMode.REAL, paths)
    with open_connection(demo) as c:
        demo_backup = bk.create_backup(c, paths.backup_dir(DataMode.DEMO), DataMode.DEMO)
    before = _sha(real)
    with pytest.raises(RestoreError, match="DEMO database; it cannot be restored in REAL mode"):
        bk.restore_backup(demo_backup, real, DataMode.REAL, safety_dir=paths.backup_dir(DataMode.REAL))
    assert _sha(real) == before


def test_backup_from_newer_app_rejected(test_db, tmp_path):
    with open_connection(test_db) as c:
        b = bk.create_backup(c, tmp_path / "bk", DataMode.TEST)
    with open_connection(b) as c:
        c.execute("PRAGMA user_version = 50")
    with pytest.raises(RestoreError, match="schema version 50"):
        bk.restore_backup(b, test_db, DataMode.TEST, safety_dir=tmp_path / "safety")


def test_restoring_older_schema_backup_is_upgraded_on_open(tmp_path, paths):
    v1_dir = _dir_with(tmp_path, 1)
    old = create_database(tmp_path / "old.db", DataMode.TEST, paths, migrations_dir=v1_dir)
    with open_connection(old) as c:
        c.execute("INSERT INTO category (name) VALUES ('From v1')")
        v1_backup = bk.create_backup(c, tmp_path / "bk", DataMode.TEST)
    target = create_database(tmp_path / "current.db", DataMode.TEST, paths)
    result = bk.restore_backup(v1_backup, target, DataMode.TEST, safety_dir=tmp_path / "safety")
    assert result.schema_version_before_upgrade == 1
    with open_database(target, DataMode.TEST, paths, backup_dir=tmp_path / "bk2") as c:
        assert current_version(c) == latest_version()
        assert [r[0] for r in c.execute("SELECT name FROM category")] == ["From v1"]


def test_restore_into_missing_target_has_no_safety_copy(test_db, tmp_path):
    with open_connection(test_db) as c:
        b = bk.create_backup(c, tmp_path / "bk", DataMode.TEST)
    new_target = tmp_path / "restored" / "shop.db"
    result = bk.restore_backup(b, new_target, DataMode.TEST, safety_dir=tmp_path / "safety")
    assert result.safety_copy is None and new_target.is_file()
