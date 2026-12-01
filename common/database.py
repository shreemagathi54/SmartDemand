"""SQLite database: connections, numbered migrations, DEMO/REAL/TEST separation, backups.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from common import __version__
from common.config import AppPaths, BACKUP_RETENTION, DataMode
from common.core import (BackupError, DamagedDatabaseError, DatabaseError, DatabaseExistsError, DatabaseNotFoundError, MigrationChecksumError, MigrationError, ModeMismatchError, RestoreError, SchemaTooNewError, UnsafePathError)


# ================================================================== db
# Database layer: connections, numbered migrations, mode separation (DEMO / REAL / TEST), backup and
# restore. All SQL lives in common.repositories.


# ================================================================== connection
# The single place where SQLite connections are created.
#
# Every connection: foreign keys ON (SQLite defaults to OFF), rows accessible by column name,
# explicit transaction control. Note: `with sqlite3.connect(...)` does NOT close the connection
# in Python — use `open_connection()` here, which always closes.

BUSY_TIMEOUT_MS = 5000


def connect(path: Path | str) -> sqlite3.Connection:
    """Open a configured connection. The caller must close it (prefer `open_connection`)."""
    # isolation_level=None: no hidden implicit transactions; `transaction()` controls them.
    conn = sqlite3.connect(str(path), isolation_level=None, detect_types=0)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise DatabaseError("SQLite refused to enable foreign keys; cannot continue safely.")
    except Exception:
        conn.close()
        raise
    return conn


@contextmanager
def open_connection(path: Path | str) -> Iterator[sqlite3.Connection]:
    """`with open_connection(p) as conn:` — the connection is always closed afterwards."""
    conn = connect(path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """All-or-nothing unit of work.

    Outermost call: BEGIN IMMEDIATE ... COMMIT, or ROLLBACK on any exception.
    Nested call: a SAVEPOINT, so an inner failure undoes only the inner work
    (if the exception is caught) or everything (if it propagates).
    """
    if conn.in_transaction:
        name = f"sp_{uuid.uuid4().hex}"
        conn.execute(f"SAVEPOINT {name}")
        try:
            yield conn
        except BaseException:
            conn.execute(f"ROLLBACK TO {name}")
            conn.execute(f"RELEASE {name}")
            raise
        conn.execute(f"RELEASE {name}")
        return

    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def integrity_ok(conn: sqlite3.Connection) -> tuple[bool, str]:
    """Run SQLite's own consistency checks (file structure + foreign keys)."""
    result = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if result != "ok":
        return False, f"integrity_check: {result}"
    fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
    if fk_errors:
        return False, f"foreign_key_check: {len(fk_errors)} broken reference(s)"
    return True, "ok"


# ================================================================== migrate
# Versioned schema migrations.
#
# * Migration files: `migrations/NNNN_name.sql`, numbered 1, 2, 3 … with no gaps.
# * `PRAGMA user_version` = number of the last applied migration (the schema version).
# * Each migration runs inside one transaction together with its version bump and its
#   `schema_migration` record; if any statement fails, nothing from that migration remains.
# * A backup is taken before migrating a database that already contains tables.
# * The SHA-256 of every applied file is stored; if a released migration is edited later,
#   opening the database fails loudly instead of silently diverging.

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path

    @property
    def sql(self) -> str:
        return self.path.read_text(encoding="utf-8")

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.path.read_bytes()).hexdigest()


def discover(migrations_dir: Path = MIGRATIONS_DIR) -> list[Migration]:
    found = []
    for p in sorted(migrations_dir.glob("*.sql")):
        m = _NAME.match(p.name)
        if not m:
            raise MigrationError(f"Badly named migration file: {p.name} (expected NNNN_name.sql)")
        found.append(Migration(int(m.group(1)), m.group(2), p))
    versions = [m.version for m in found]
    if versions != list(range(1, len(found) + 1)):
        raise MigrationError(f"Migration numbers must be 1..N without gaps or duplicates; found {versions}")
    return found


def latest_version(migrations_dir: Path = MIGRATIONS_DIR) -> int:
    return len(discover(migrations_dir))


def current_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _has_tables(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT EXISTS (SELECT 1 FROM sqlite_master WHERE type = 'table')").fetchone()[0] == 1


def verify_applied_checksums(conn: sqlite3.Connection, migrations: list[Migration]) -> None:
    if current_version(conn) == 0:
        return
    recorded = {r["version"]: r["sha256"] for r in conn.execute("SELECT version, sha256 FROM schema_migration")}
    for m in migrations[: current_version(conn)]:
        if recorded.get(m.version) != m.sha256:
            raise MigrationChecksumError(
                f"Migration {m.path.name} differs from the version applied to this database. "
                "Released migrations must never be edited; restore the original file.")


def migrate(conn: sqlite3.Connection,
            migrations_dir: Path = MIGRATIONS_DIR,
            backup: Callable[[], Path] | None = None) -> list[int]:
    """Apply all pending migrations. Returns the versions applied (empty if up to date).

    `backup` is called once before the first pending migration if the database is not empty.
    """
    migrations = discover(migrations_dir)
    version = current_version(conn)
    if version > len(migrations):
        raise SchemaTooNewError(
            f"This database has schema version {version}, but this app only knows up to "
            f"{len(migrations)}. It was created by a newer app version; update the app.")
    verify_applied_checksums(conn, migrations)

    pending = migrations[version:]
    if pending and backup is not None and _has_tables(conn):
        backup()

    applied = []
    for m in pending:
        if conn.in_transaction:
            raise MigrationError("Cannot migrate inside an open transaction.")
        # executescript runs the whole file; BEGIN/COMMIT make it one atomic unit.
        # user_version and schema_migration are updated inside the same transaction.
        script = (
            "BEGIN IMMEDIATE;\n" + m.sql + "\n;"
            f"\nINSERT INTO schema_migration (version, name, sha256) VALUES ({m.version}, '{m.name}', '{m.sha256}');"
            f"\nPRAGMA user_version = {m.version};\nCOMMIT;"
        )
        try:
            conn.executescript(script)
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(f"Migration {m.path.name} failed and was rolled back: {exc}") from exc
        applied.append(m.version)
    return applied


# ================================================================== backup
# Backup and restore foundations.
#
# Backups use SQLite's online-backup API, which produces a consistent copy even while the
# database is open. File names carry the mode, a timestamp and the reason:
#     DEMO_20261012-143005-123456_pre-migration.db
#
# Restore never overwrites anything until the backup has been verified (integrity, foreign
# keys, mode, schema version), and always takes a safety copy of the current file first.
# The caller must close its own connections to the target before restoring.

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
    interrupted or failed backup never leaves a file that looks like a real backup.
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


# ================================================================== database
# Create and open shop databases with data-mode protection.
#
# * `create_database(path, mode)` builds the schema and records the mode in `app_meta`.
#   It builds in a temporary file and renames it at the end, so a crash never leaves a
#   half-initialised database behind.
# * `open_database(path, expected_mode)` refuses a file whose recorded mode differs, applies
#   pending migrations (backing up first), and always closes the connection afterwards.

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
                    backup=lambda: create_backup(conn, backup_dir, expected_mode, reason="pre-migration"))
        except sqlite3.DatabaseError as exc:          # not a database / damaged file: say so in the app's terms
            raise DamagedDatabaseError(f"The {expected_mode.value} database file cannot be read ({exc}). "
                                       "It may be damaged.") from exc
        yield conn
    finally:
        conn.close()
