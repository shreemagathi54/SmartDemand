"""Column-level schema reference generated from a real, fully migrated database (Phase 11).

docs/DATABASE_DESIGN.md §9 is produced by `python scripts/schema_doc.py --write`; a test fails if the
document and the schema ever disagree. Table names come from sqlite_master of the database itself
(not from user input), so the PRAGMA statements below are safe.
"""

from __future__ import annotations

import sqlite3

START, END = "<!-- schema-columns:start -->", "<!-- schema-columns:end -->"


def _tables(conn: sqlite3.Connection, kind: str) -> list[tuple[str, str]]:
    return conn.execute("SELECT name, COALESCE(sql, '') FROM sqlite_master WHERE type = ? "
                        "AND name NOT LIKE 'sqlite_%' ORDER BY name", (kind,)).fetchall()


def render_markdown(conn: sqlite3.Connection) -> str:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    out = [f"Generated from a freshly created database at schema version {version}. "
           "PK = primary key; FK = foreign key (target, ON DELETE action). STRICT tables reject values of the "
           "wrong type.", ""]
    triggers = {}
    for name, tbl in conn.execute("SELECT name, tbl_name FROM sqlite_master WHERE type = 'trigger' ORDER BY name"):
        triggers.setdefault(tbl, []).append(name)
    for table, sql in _tables(conn, "table"):
        cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
        fks = {r[3]: f"FK → {r[2]}.{r[4] or 'id'} ({r[6]})" for r in conn.execute(f"PRAGMA foreign_key_list({table})")}
        indexes = conn.execute(f"PRAGMA index_list({table})").fetchall()
        strict = " · STRICT" if sql.rstrip().upper().endswith("STRICT") else ""
        out += [f"#### {table}", "", f"CHECK clauses: {sql.upper().count('CHECK')}{strict}", "",
                "| Column | Type | Required | Default | Key |", "|---|---|---|---|---|"]
        for _cid, col, typ, notnull, default, pk in cols:
            key = ", ".join(k for k in ("PK" if pk else "", fks.get(col, "")) if k)
            out.append(f"| {col} | {typ or '—'} | {'yes' if notnull or pk else 'no'} | "
                       f"{'' if default is None else str(default).replace('|', '/')} | {key} |")
        named = []
        for _seq, iname, unique, origin, partial in indexes:
            cols_in = ", ".join(r[2] for r in conn.execute(f"PRAGMA index_info({iname})"))
            label = ("unique " if unique else "") + ("partial " if partial else "")
            named.append(f"{iname} ({label}{cols_in})" if not iname.startswith("sqlite_autoindex")
                         else f"automatic {label}index ({cols_in})")
        out += ["", "Indexes: " + ("; ".join(named) if named else "none") + ".",
                "Triggers: " + (", ".join(triggers.get(table, [])) or "none") + ".", ""]
    views = [v for v, _ in _tables(conn, "view")]
    out.append("Views: " + ", ".join(views) + ".")
    return "\n".join(out).rstrip() + "\n"
