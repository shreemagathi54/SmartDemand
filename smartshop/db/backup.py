"""Backup and restore foundations.

Backups use SQLite's online-backup API, which produces a consistent copy even while the
database is open. File names carry the mode, a timestamp and the reason:
    DEMO_20261012-143005-123456_pre-migration.db

Restore never overwrites anything until the backup has been verified (integrity, foreign
keys, mode, schema version), and always takes a safety copy of the current file first.
The caller must close its own connections to the target before restoring.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from smartshop.config import BACKUP_RETENTION, DataMode
from smartshop.core.errors import BackupError, RestoreError
from smartshop.db.connection import connect, integrity_ok
from smartshop.db.migrate import MIGRATIONS_DIR, latest_version

MANUAL = "manual"
SUMMARY_TABLES = ("variant", "supplier", "sales_transaction", "monthly_sales_total", "stock_movement", "purchase",
                  "forecast_run", "recommendation_run", "audit_log")
_REASON = re.compile(r"^[a-z0-9-]{1,40}$")
_FILE = re.compile(r"^(DEMO|REAL|TEST)_(\d{8}-\d{6}-\d{6})_([a-z0-9-]+)\.db$")


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    mode: str | None
    schema_version: int
    integrity: str


@dataclass(frozen=True)
class RestoreResult:
    restored_from: Path
    safety_copy: Path | None
    schema_version_before_upgrade: int


def _ro_uri(path: Path) -> str:
    """Read-only SQLite URI; as_uri() handles Windows drive letters and spaces."""
    return path.resolve().as_uri() + "?mode=ro"


def _copy(src: sqlite3.Connection, dest_path: Path) -> None:
    dest = sqlite3.connect(str(dest_path))
    try:
        src.backup(dest)
    finally:
        dest.close()


def create_backup(conn: sqlite3.Connection, backup_dir: Path, mode: DataMode, reason: str = MANUAL) -> Path:
    """Write a verified copy of an open database into backup_dir and return its path.

    The copy is written to '<name>.partial' and renamed only after it passes verification, so an
    interrupted or failed backup never leaves a file that looks like a real backup (D-062).
    """
    if not _REASON.match(reason):
        raise BackupError(f"Invalid backup reason '{reason}' (use lowercase letters, digits, '-').")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = backup_dir / f"{mode.value}_{stamp}_{reason}.db"
    if target.exists():
        raise BackupError(f"Backup file {target.name} already exists.")
    partial = target.with_name(target.name + ".partial")
    try:
        _copy(conn, partial)
        info = inspect_backup(partial)
        if info.integrity != "ok":
            raise BackupError(f"Backup copy failed verification ({info.integrity}); nothing kept.")
        os.replace(partial, target)
    except (sqlite3.Error, OSError) as exc:
        raise BackupError(f"Backup failed: {exc}") from exc
    finally:
        partial.unlink(missing_ok=True)
    if reason != MANUAL:
        prune_backups(backup_dir, mode)
    return target


def _raw_safety_copy(target_path: Path, safety_dir: Path, mode: DataMode) -> Path:
    """Byte-for-byte copy of a database that cannot be backed up normally (e.g. it is damaged)."""
    safety_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dest = safety_dir / f"{mode.value}_{stamp}_pre-restore-unverified.db"
    shutil.copy2(target_path, dest)
    return dest


def summarize(path: Path) -> dict[str, int | str | None]:
    """Read-only row counts and dates of a database file, for a restore preview (never raises)."""
    out: dict[str, int | str | None] = {}
    try:
        conn = sqlite3.connect(_ro_uri(path), uri=True)
    except sqlite3.Error:
        return out
    try:
        for table in SUMMARY_TABLES:
            try:
                out[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.Error:
                out[table] = None
        try:
            out["created_at"] = (conn.execute("SELECT value FROM app_meta WHERE key = 'created_at'").fetchone() or [None])[0]
            out["last_change"] = conn.execute("SELECT MAX(ts) FROM audit_log").fetchone()[0]
        except sqlite3.Error:
            pass
    finally:
        conn.close()
    return out


def inspect_backup(path: Path) -> BackupInfo:
    """Read mode, schema version and integrity of a database file without changing it."""
    if not path.is_file():
        raise RestoreError(f"Backup file not found: {path}")
    try:
        conn = sqlite3.connect(_ro_uri(path), uri=True)
        try:
            ok, detail = integrity_ok(conn)
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            try:
                row = conn.execute("SELECT value FROM app_meta WHERE key = 'mode'").fetchone()
                mode = row[0] if row else None
            except sqlite3.Error:
                mode = None
        finally:
            conn.close()
    except sqlite3.DatabaseError as exc:
        return BackupInfo(path, None, 0, f"unreadable: {exc}")
    return BackupInfo(path, mode, version, "ok" if ok else detail)


def list_backups(backup_dir: Path, mode: DataMode) -> list[Path]:
    """Backups of this mode, oldest first (timestamp order)."""
    if not backup_dir.is_dir():
        return []
    files = [p for p in backup_dir.iterdir() if (m := _FILE.match(p.name)) and m.group(1) == mode.value]
    return sorted(files, key=lambda p: _FILE.match(p.name).group(2))


def prune_backups(backup_dir: Path, mode: DataMode, keep: int = BACKUP_RETENTION) -> list[Path]:
    """Delete the oldest *automatic* backups beyond `keep`. Manual backups are never deleted."""
    automatic = [p for p in list_backups(backup_dir, mode) if _FILE.match(p.name).group(3) != MANUAL]
    removed = automatic[:-keep] if keep > 0 else automatic
    for p in removed:
        p.unlink()
    return removed


def restore_backup(backup_path: Path, target_path: Path, mode: DataMode, safety_dir: Path,
                   migrations_dir: Path = MIGRATIONS_DIR) -> RestoreResult:
    """Replace target_path with backup_path after verification. See module docstring."""
    info = inspect_backup(backup_path)
    if info.integrity != "ok":
        raise RestoreError(f"Backup is damaged and was not restored ({info.integrity}).")
    if info.mode != mode.value:
        raise RestoreError(f"Backup is a {info.mode} database; it cannot be restored in {mode.value} mode.")
    supported = latest_version(migrations_dir)
    if info.schema_version > supported:
        raise RestoreError(f"Backup has schema version {info.schema_version}; this app supports up to {supported}.")

    safety_copy = None
    if target_path.exists():
        try:
            current = connect(target_path)
            try:
                safety_copy = create_backup(current, safety_dir, mode, reason="pre-restore")
            finally:
                current.close()
        except (BackupError, sqlite3.Error):
            # The current file may be the damaged one we are recovering from: keep it byte for byte instead.
            safety_copy = _raw_safety_copy(target_path, safety_dir, mode)
        for suffix in ("-journal", "-wal"):
            if target_path.with_name(target_path.name + suffix).exists():
                raise RestoreError("The current database has an unfinished transaction (a '" + suffix + "' file "
                                   "exists). Close other browser tabs of the app, restart it, then try again. "
                                   "Nothing was changed.")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = target_path.with_name(target_path.name + ".restoring")
    tmp.unlink(missing_ok=True)
    try:
        src = sqlite3.connect(_ro_uri(backup_path), uri=True)
        try:
            _copy(src, tmp)
        finally:
            src.close()
        check = inspect_backup(tmp)
        if check.integrity != "ok" or check.mode != mode.value:
            raise RestoreError("Restored copy failed verification; the current database was left unchanged.")
        os.replace(tmp, target_path)
    finally:
        tmp.unlink(missing_ok=True)
    return RestoreResult(backup_path, safety_copy, info.schema_version)
