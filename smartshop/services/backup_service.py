"""Backups and safe restore (Phases 8–9). Builds on the verified copy/restore code in db.backup.

Rules (D-062):
* A backup goes only into the active mode's own backup folder, is verified before it gets its final
  name, and is reported with its folder, file name, size and row counts — or with the error.
* Restore needs a typed confirmation, checks the file first (readable, integrity, foreign keys, mode,
  schema version), keeps a safety copy of the current database, swaps files atomically, upgrades an
  older backup through the normal migrations, re-checks integrity and records an audit row.
* Every backup / restore attempt is appended to data/<mode>/logs/operations.log: time, action, file
  names and result only — never shop records.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from smartshop.config import AppPaths, DataMode
from smartshop.core.errors import BackupError, RestoreError
from smartshop.db import backup
from smartshop.db.connection import integrity_ok, transaction
from smartshop.db.database import open_database
from smartshop.db.migrate import current_version, latest_version
from smartshop.db.repositories import audit

CONFIRM_WORD = "RESTORE"
MAX_UPLOAD_BYTES = 200 * 1024 * 1024


@dataclass(frozen=True)
class RestoreOutcome:
    restored_from: str
    safety_copy: str | None
    safety_copy_verified: bool
    schema_before: int
    schema_after: int
    counts_after: dict[str, Any]
    guidance: str


def oplog(paths: AppPaths, mode: DataMode, action: str, result: str, detail: str = "") -> None:
    """Append one line to the mode's operations log (no shop data). Logging must never break the action."""
    try:
        folder = paths.log_dir(mode)
        folder.mkdir(parents=True, exist_ok=True)
        line = f"{datetime.now().isoformat(timespec='seconds')}\t{mode.value}\t{action}\t{result}\t{detail}\n"
        with open(folder / "operations.log", "a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        pass


def describe(path: Path) -> dict[str, Any]:
    m = backup._FILE.match(path.name)
    when = datetime.strptime(m.group(2), "%Y%m%d-%H%M%S-%f") if m else None
    return {"file": path.name, "folder": str(path.parent), "mode": m.group(1) if m else "?",
            "reason": m.group(3) if m else "?", "created": when.strftime("%Y-%m-%d %H:%M:%S") if when else "?",
            "size_kb": round(path.stat().st_size / 1024, 1)}


def create_manual_backup(conn, paths: AppPaths, mode: DataMode) -> dict[str, Any]:
    """Back up the open database; returns where it went and what it contains (verified), or raises."""
    try:
        path = backup.create_backup(conn, paths.backup_dir(mode), mode, backup.MANUAL)
    except BackupError as exc:
        oplog(paths, mode, "BACKUP", "FAILED", str(exc))
        raise
    info = {**describe(path), "counts": backup.summarize(path)}
    with transaction(conn):
        audit.record(conn, "database", None, "BACKUP", after={"file": path.name, "size_kb": info["size_kb"]})
    oplog(paths, mode, "BACKUP", "OK", path.name)
    return info


def list_backups(paths: AppPaths, mode: DataMode) -> list[dict[str, Any]]:
    """Newest first."""
    return [describe(p) for p in reversed(backup.list_backups(paths.backup_dir(mode), mode))]


def check_backup(path: Path, mode: DataMode) -> dict[str, Any]:
    """Everything the owner needs to decide on a restore. `problems` empty ⇔ it can be restored."""
    info = backup.inspect_backup(path)
    problems = []
    if info.integrity != "ok":
        problems.append(f"The file is damaged or is not a database ({info.integrity}).")
    elif info.mode != mode.value:
        problems.append(f"It is a {info.mode or 'unknown-mode'} database; only {mode.value} backups can be restored "
                        f"in {mode.value} mode.")
    elif info.schema_version > latest_version():
        problems.append(f"It was made by a newer version of the app (schema {info.schema_version}); "
                        f"this app supports up to {latest_version()}.")
    return {"mode": info.mode, "schema_version": info.schema_version, "integrity": info.integrity,
            "counts": backup.summarize(path) if not problems else {}, "problems": problems}


def restore(paths: AppPaths, mode: DataMode, backup_path: Path, confirmation: str) -> RestoreOutcome:
    """Replace the active database with a backup. The caller must not hold a connection to it."""
    if confirmation.strip() != CONFIRM_WORD:
        raise RestoreError(f"Type {CONFIRM_WORD} (capital letters) to confirm the restore. Nothing was changed.")
    target = paths.db_path(mode)
    try:
        result = backup.restore_backup(Path(backup_path), target, mode, paths.backup_dir(mode))
    except (RestoreError, BackupError, OSError, sqlite3.Error) as exc:
        oplog(paths, mode, "RESTORE", "REFUSED", f"{Path(backup_path).name}: {exc}")
        raise RestoreError(f"{exc}" if isinstance(exc, RestoreError) else f"Restore failed: {exc}. "
                           "The current database was left unchanged.") from exc
    # Open through the normal path: checks the mode and upgrades an older backup with the migrations.
    with open_database(target, mode, paths) as conn:
        ok, detail = integrity_ok(conn)
        schema_after = current_version(conn)
        if not ok:                                       # should be impossible after the checks above
            oplog(paths, mode, "RESTORE", "INTEGRITY FAILED", detail)
            raise RestoreError(f"The restored database failed its integrity check ({detail}). Restore the safety "
                               f"copy {result.safety_copy.name if result.safety_copy else ''} to go back.")
        with transaction(conn):
            audit.record(conn, "database", None, "RESTORE",
                         after={"from": Path(backup_path).name,
                                "safety_copy": result.safety_copy.name if result.safety_copy else None,
                                "schema_before": result.schema_version_before_upgrade, "schema_after": schema_after})
    counts = backup.summarize(target)
    safety = result.safety_copy.name if result.safety_copy else None
    verified = bool(safety) and "unverified" not in safety
    guidance = (f"Everything entered after this backup was made is no longer in the database. "
                + (f"The previous database was saved first as {safety} in the backups folder; restore that file "
                   "to undo this restore." if safety else "There was no previous database to keep."))
    if safety and not verified:
        guidance += (" The previous database could not be read normally (it may be damaged), so it was kept as an "
                     "exact file copy without verification.")
    oplog(paths, mode, "RESTORE", "OK", f"from {Path(backup_path).name}; safety copy {safety}")
    return RestoreOutcome(Path(backup_path).name, safety, verified, result.schema_version_before_upgrade,
                          schema_after, counts, guidance)


def stage_upload(paths: AppPaths, mode: DataMode, file_name: str, data: bytes) -> Path:
    """Save an uploaded backup file inside the mode's backup folder for checking (never over a real file)."""
    if not data:
        raise RestoreError("The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise RestoreError("The uploaded file is larger than 200 MB; it is not a backup of this app.")
    folder = paths.backup_dir(mode) / "uploaded"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    safe = "".join(c for c in Path(file_name).stem if c.isalnum() or c in "-_")[:40] or "upload"
    dest = folder / f"{stamp}_{safe}.db"
    tmp = dest.with_name(dest.name + ".partial")
    try:
        tmp.write_bytes(data)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    oplog(paths, mode, "UPLOAD", "STAGED", dest.name)
    return dest
