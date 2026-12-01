"""The single place where SQLite connections are created.

Every connection: foreign keys ON (SQLite defaults to OFF), rows accessible by column name,
explicit transaction control. Note: `with sqlite3.connect(...)` does NOT close the connection
in Python — use `open_connection()` here, which always closes.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from smartshop.core.errors import DatabaseError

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
