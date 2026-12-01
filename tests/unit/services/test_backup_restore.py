"""Backup → change → restore round trips, corrupted / wrong backups, interrupted operations, damaged
current database, older-schema backups, and the operations log."""

import hashlib
import os
import shutil
import sqlite3

import pytest

from smartshop.config import AppPaths, DataMode
from smartshop.core.errors import BackupError, DamagedDatabaseError, RestoreError
from smartshop.db import backup
from smartshop.db.connection import connect, integrity_ok
from smartshop.db.database import create_database, open_database
from smartshop.db.migrate import MIGRATIONS_DIR, latest_version
from smartshop.demo.sample_shop import load_sample_shop
from smartshop.services import backup_service as bk
from smartshop.services import inventory_service as inv
from smartshop.services import sales_service as sales

def fingerprint(db) -> dict[str, tuple[int, str]]:
    """Row count and content hash of EVERY table (Phase 10: was 12 business tables). audit_log is excluded
    because a restore adds its RESTORE entry; the round-trip test checks the audit rows separately."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        out = {}
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                             "AND name NOT LIKE 'sqlite_%' AND name <> 'audit_log' ORDER BY name")]
        assert len(tables) > 20, tables
        for t in tables:                                              # names read from the schema itself
            rows = conn.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()
            out[t] = (len(rows), hashlib.sha256(repr(rows).encode()).hexdigest())
        return out
    finally:
        conn.close()


def file_hash(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


@pytest.fixture
def demo(paths: AppPaths):
    db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    with open_database(db, DataMode.DEMO, paths) as conn:
        load_sample_shop(conn, with_forecast_and_plan=True)
    return db


def _backup(paths, mode=DataMode.DEMO):
    with open_database(paths.db_path(mode), mode, paths) as conn:
        return bk.create_manual_backup(conn, paths, mode)


def test_backup_change_restore_returns_identical_data(paths, demo):
    before = fingerprint(demo)
    info = _backup(paths)
    assert info["folder"] == str(paths.backup_dir(DataMode.DEMO)) and info["counts"]["variant"] == 11
    with open_database(demo, DataMode.DEMO, paths) as conn:          # change things after the backup
        vid = conn.execute("SELECT id FROM variant WHERE sku = 'GP-BLU-05'").fetchone()[0]
        inv.adjust_stock(conn, vid, -5, "Damaged in rain")
        sales.add_transaction(conn, vid, "2026-09-30", 7)
    assert fingerprint(demo) != before
    out = bk.restore(paths, DataMode.DEMO, paths.backup_dir(DataMode.DEMO) / info["file"], "RESTORE")
    assert fingerprint(demo) == before                              # identical row counts and contents
    with open_database(demo, DataMode.DEMO, paths) as conn:
        assert integrity_ok(conn)[0]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        last = conn.execute("SELECT action, after_json FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        assert last[0] == "RESTORE" and info["file"] in last[1]
        restored_audit = conn.execute("SELECT * FROM audit_log WHERE action <> 'RESTORE' ORDER BY id").fetchall()
    backup_conn = sqlite3.connect(f"file:{paths.backup_dir(DataMode.DEMO) / info['file']}?mode=ro", uri=True)
    try:
        assert [tuple(r) for r in restored_audit] == backup_conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    finally:
        backup_conn.close()
    assert out.safety_copy and out.safety_copy_verified and "restore that file to undo" in out.guidance
    safety = paths.backup_dir(DataMode.DEMO) / out.safety_copy
    assert fingerprint(safety)["stock_movement"][0] == before["stock_movement"][0] + 1    # the change is kept there


def test_restore_needs_the_typed_word(paths, demo):
    info = _backup(paths)
    h = file_hash(demo)
    for word in ("", "restore", "yes", "RESTOR"):
        with pytest.raises(RestoreError, match="Type RESTORE"):
            bk.restore(paths, DataMode.DEMO, paths.backup_dir(DataMode.DEMO) / info["file"], word)
    assert file_hash(demo) == h
    assert len(bk.list_backups(paths, DataMode.DEMO)) == 1           # no safety copy taken for a refused restore


@pytest.mark.parametrize("make_bad", ["truncated", "random", "text", "empty_sqlite", "damaged_pages"])
def test_corrupted_backups_are_refused_and_nothing_changes(paths, demo, tmp_path, make_bad):
    good = paths.backup_dir(DataMode.DEMO) / _backup(paths)["file"]
    bad = tmp_path / "bad.db"
    if make_bad == "truncated":
        bad.write_bytes(good.read_bytes()[: good.stat().st_size // 3])
    elif make_bad == "random":
        bad.write_bytes(os.urandom(50_000))
    elif make_bad == "text":
        bad.write_text("sku,quantity\nGP-1,5\n")
    elif make_bad == "damaged_pages":
        # The file stays readable and its mode (DEMO) is intact, but an index now points at another index's
        # pages: only SQLite's integrity check can tell that the file is damaged.
        shutil.copy(good, bad)
        c = sqlite3.connect(bad)
        name = c.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'monthly_sales_total' "
                         "AND sql IS NOT NULL").fetchone()[0]
        other = c.execute("SELECT rootpage FROM sqlite_master WHERE type = 'index' AND tbl_name = 'stock_movement' "
                          "AND sql IS NOT NULL").fetchone()[0]
        c.execute("PRAGMA writable_schema = ON")
        c.execute("UPDATE sqlite_master SET rootpage = ? WHERE name = ?", (other, name))
        c.commit()
        c.close()
        info = backup.inspect_backup(bad)
        assert info.mode == "DEMO" and info.integrity != "ok", info  # the case this parameter exists for
    else:
        sqlite3.connect(bad).close()                                # a valid but empty SQLite file (no mode)
    check = bk.check_backup(bad, DataMode.DEMO)
    assert check["problems"]
    h = file_hash(demo)
    with pytest.raises(RestoreError, match="damaged|cannot be restored|only DEMO|DEMO mode"):
        bk.restore(paths, DataMode.DEMO, bad, "RESTORE")
    assert file_hash(demo) == h
    assert not list(demo.parent.glob("*.restoring"))
    assert [b["file"] for b in bk.list_backups(paths, DataMode.DEMO)] == [good.name], \
        "refused before anything else happens: no safety copy is made for a bad file"
    log = (paths.log_dir(DataMode.DEMO) / "operations.log").read_text()
    assert "RESTORE\tREFUSED" in log


def test_wrong_mode_and_newer_schema_backups_are_refused(paths, demo, tmp_path):
    real = create_database(paths.db_path(DataMode.REAL), DataMode.REAL, paths)
    real_backup = paths.backup_dir(DataMode.REAL) / _backup(paths, DataMode.REAL)["file"]
    assert "only DEMO backups" in bk.check_backup(real_backup, DataMode.DEMO)["problems"][0]
    with pytest.raises(RestoreError, match="REAL database"):
        bk.restore(paths, DataMode.DEMO, real_backup, "RESTORE")
    newer = tmp_path / "newer.db"
    shutil.copy(paths.backup_dir(DataMode.DEMO) / _backup(paths)["file"], newer)
    c = sqlite3.connect(newer)
    c.execute(f"PRAGMA user_version = {latest_version() + 1}")
    c.close()
    assert "newer version" in bk.check_backup(newer, DataMode.DEMO)["problems"][0]
    with pytest.raises(RestoreError, match="supports up to"):
        bk.restore(paths, DataMode.DEMO, newer, "RESTORE")
    assert real.exists()


def test_interrupted_backup_leaves_no_file(paths, demo, monkeypatch):
    def broken_copy(src, dest_path):
        dest_path.write_bytes(b"half a database")                    # something was written…
        raise OSError("disk full")                                   # …then the copy failed
    monkeypatch.setattr(backup, "_copy", broken_copy)
    with pytest.raises(BackupError, match="disk full"):
        _backup(paths)
    folder = paths.backup_dir(DataMode.DEMO)
    assert list(folder.glob("*.db")) == [] and list(folder.glob("*.partial")) == []
    assert "BACKUP\tFAILED" in (paths.log_dir(DataMode.DEMO) / "operations.log").read_text()


def test_interrupted_restore_keeps_the_current_database(paths, demo, monkeypatch):
    good = paths.backup_dir(DataMode.DEMO) / _backup(paths)["file"]
    with open_database(demo, DataMode.DEMO, paths) as conn:
        inv.adjust_stock(conn, 1, 3, "Found a box")
    h = file_hash(demo)

    def broken_replace(src, dst):
        raise OSError("power cut during the swap")
    monkeypatch.setattr(backup.os, "replace", broken_replace)
    with pytest.raises(RestoreError, match="left unchanged"):
        bk.restore(paths, DataMode.DEMO, good, "RESTORE")
    assert file_hash(demo) == h and not list(demo.parent.glob("*.restoring"))
    monkeypatch.undo()

    real_copy = backup._copy

    def copy_fails_for_restore(src, dest_path):
        if dest_path.name.endswith(".restoring"):
            raise sqlite3.OperationalError("I/O error")
        return real_copy(src, dest_path)
    monkeypatch.setattr(backup, "_copy", copy_fails_for_restore)
    with pytest.raises(RestoreError):
        bk.restore(paths, DataMode.DEMO, good, "RESTORE")
    assert file_hash(demo) == h and not list(demo.parent.glob("*.restoring"))


def test_restore_over_a_damaged_database(paths, demo):
    good = paths.backup_dir(DataMode.DEMO) / _backup(paths)["file"]
    before = fingerprint(good)
    damaged = os.urandom(4096)
    demo.write_bytes(damaged)                                        # the shop database is now garbage
    with pytest.raises(DamagedDatabaseError, match="cannot be read"):
        with open_database(demo, DataMode.DEMO, paths):
            pass
    out = bk.restore(paths, DataMode.DEMO, good, "RESTORE")
    assert fingerprint(demo) == before
    assert not out.safety_copy_verified and "damaged" in out.guidance
    assert (paths.backup_dir(DataMode.DEMO) / out.safety_copy).read_bytes() == damaged    # kept byte for byte


def test_older_backup_is_upgraded_after_restore(paths, tmp_path):
    old_dir = tmp_path / "migrations_v6"
    old_dir.mkdir()
    for f in sorted(MIGRATIONS_DIR.glob("000[1-6]_*.sql")):
        shutil.copy(f, old_dir)
    db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths, migrations_dir=old_dir)
    conn = connect(db)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 6
    conn.execute("INSERT INTO category (name) VALUES ('Pens')")
    conn.commit()
    old_backup = backup.create_backup(conn, paths.backup_dir(DataMode.DEMO), DataMode.DEMO)
    conn.close()
    out = bk.restore(paths, DataMode.DEMO, old_backup, "RESTORE")
    assert (out.schema_before, out.schema_after) == (6, latest_version())
    with open_database(db, DataMode.DEMO, paths) as c:
        assert c.execute("SELECT name FROM category").fetchall()[0][0] == "Pens"


def test_unfinished_transaction_blocks_restore(paths, demo):
    good = paths.backup_dir(DataMode.DEMO) / _backup(paths)["file"]
    journal = demo.with_name(demo.name + "-journal")
    journal.write_bytes(b"")                                         # as if another tab were mid-write
    h = file_hash(demo)
    try:
        with pytest.raises(RestoreError, match="unfinished transaction"):
            bk.restore(paths, DataMode.DEMO, good, "RESTORE")
        assert file_hash(demo) == h
    finally:
        journal.unlink()


def test_uploaded_backup_is_staged_safely_and_restorable(paths, demo):
    good = paths.backup_dir(DataMode.DEMO) / _backup(paths)["file"]
    staged = bk.stage_upload(paths, DataMode.DEMO, "../../etc/my shop backup!.db", good.read_bytes())
    assert staged.parent == paths.backup_dir(DataMode.DEMO) / "uploaded" and ".." not in staged.name
    assert bk.check_backup(staged, DataMode.DEMO)["problems"] == []
    assert bk.list_backups(paths, DataMode.DEMO)[0]["file"] == good.name     # uploads are not listed as backups
    with pytest.raises(RestoreError, match="empty"):
        bk.stage_upload(paths, DataMode.DEMO, "x.db", b"")
    bk.restore(paths, DataMode.DEMO, staged, "RESTORE")


def test_operations_log_has_no_shop_records(paths, demo):
    info = _backup(paths)
    bk.restore(paths, DataMode.DEMO, paths.backup_dir(DataMode.DEMO) / info["file"], "RESTORE")
    log = (paths.log_dir(DataMode.DEMO) / "operations.log").read_text()
    assert "BACKUP\tOK" in log and "RESTORE\tOK" in log
    for private in ("GP-BLU-05", "Gel pen", "Erode", "0424"):
        assert private not in log
