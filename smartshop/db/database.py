"""Create and open shop databases with data-mode protection (DECISION_LOG D-004).

* `create_database(path, mode)` builds the schema and records the mode in `app_meta`.
  It builds in a temporary file and renames it at the end, so a crash never leaves a
  half-initialised database behind.
* `open_database(path, expected_mode)` refuses a file whose recorded mode differs, applies
  pending migrations (backing up first), and always closes the connection afterwards.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from smartshop import __version__
from smartshop.config import AppPaths, DataMode
from smartshop.core.errors import (DamagedDatabaseError, DatabaseError, DatabaseExistsError, DatabaseNotFoundError,
                                   ModeMismatchError, UnsafePathError)
from smartshop.db import backup as backup_mod
from smartshop.db.connection import connect, transaction
from smartshop.db.migrate import MIGRATIONS_DIR, migrate


def _check_path_safety(path: Path, mode: DataMode, paths: AppPaths) -> None:
    """A database may only live in its own mode's folder (TEST: anywhere outside data/)."""
    resolved = path.resolve()
    data_dir = paths.data_dir.resolve()
    if mode is DataMode.TEST:
        if resolved.is_relative_to(data_dir):
            raise UnsafePathError(f"TEST databases must not be created inside the data folder ({data_dir}).")
        return
    own = paths.mode_dir(mode).resolve()
    for other in (DataMode.DEMO, DataMode.REAL):
        if other is not mode and resolved.is_relative_to(paths.mode_dir(other).resolve()):
            raise UnsafePathError(f"A {mode.value} database cannot be placed in the {other.value} folder.")
    if not resolved.is_relative_to(own):
        raise UnsafePathError(f"{mode.value} databases must be inside {own}.")


def read_mode(conn: sqlite3.Connection) -> str | None:
    try:
        row = conn.execute("SELECT value FROM app_meta WHERE key = 'mode'").fetchone()
    except sqlite3.OperationalError:
        return None
    return row[0] if row else None


def create_database(path: Path, mode: DataMode, paths: AppPaths | None = None,
                    migrations_dir: Path = MIGRATIONS_DIR) -> Path:
    paths = paths or AppPaths.from_env()
    path = Path(path)
    _check_path_safety(path, mode, paths)
    if path.exists():
        raise DatabaseExistsError(f"{path} already exists; it will not be overwritten.")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".creating")
    if tmp.exists():
        tmp.unlink()  # leftover from an interrupted earlier attempt; never a live database
    conn = connect(tmp)
    try:
        migrate(conn, migrations_dir)
        with transaction(conn):
            conn.execute("INSERT INTO app_meta (key, value) VALUES ('mode', ?)", (mode.value,))
            conn.execute("INSERT INTO app_meta (key, value) VALUES ('created_by_version', ?)", (__version__,))
            conn.execute("INSERT INTO app_meta (key, value) VALUES ('created_at', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))")
    except BaseException:
        conn.close()
        tmp.unlink(missing_ok=True)
        raise
    conn.close()
    os.replace(tmp, path)
    return path


def check_mode(conn: sqlite3.Connection, expected: DataMode, path: Path) -> None:
    recorded = read_mode(conn)
    if recorded is None:
        raise DatabaseError(f"{path} is not a Smart Demand database (no data mode recorded).")
    if recorded != expected.value:
        raise ModeMismatchError(
            f"{path.name} is a {recorded} database but was opened in {expected.value} mode. "
            "Demo, test and real-shop data are never mixed.")


@contextmanager
def open_database(path: Path, expected_mode: DataMode, paths: AppPaths | None = None,
                  migrations_dir: Path = MIGRATIONS_DIR, backup_dir: Path | None = None
                  ) -> Iterator[sqlite3.Connection]:
    """Open an existing database for use. The connection is closed when the block ends."""
    paths = paths or AppPaths.from_env()
    path = Path(path)
    _check_path_safety(path, expected_mode, paths)
    if not path.is_file():
        raise DatabaseNotFoundError(f"No database at {path}. Create it first.")
    if backup_dir is None:
        backup_dir = path.parent / "backups" if expected_mode is DataMode.TEST else paths.backup_dir(expected_mode)
    conn = connect(path)
    try:
        try:
            check_mode(conn, expected_mode, path)
            migrate(conn, migrations_dir,
                    backup=lambda: backup_mod.create_backup(conn, backup_dir, expected_mode, reason="pre-migration"))
        except sqlite3.DatabaseError as exc:          # not a database / damaged file: say so in the app's terms
            raise DamagedDatabaseError(f"The {expected_mode.value} database file cannot be read ({exc}). "
                                       "It may be damaged.") from exc
        yield conn
    finally:
        conn.close()
