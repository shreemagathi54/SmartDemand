"""Versioned schema migrations (DECISION_LOG D-005).

* Migration files: `migrations/NNNN_name.sql`, numbered 1, 2, 3 … with no gaps.
* `PRAGMA user_version` = number of the last applied migration (the schema version).
* Each migration runs inside one transaction together with its version bump and its
  `schema_migration` record; if any statement fails, nothing from that migration remains.
* A backup is taken before migrating a database that already contains tables.
* The SHA-256 of every applied file is stored; if a released migration is edited later,
  opening the database fails loudly instead of silently diverging.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from smartshop.core.errors import MigrationChecksumError, MigrationError, SchemaTooNewError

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
