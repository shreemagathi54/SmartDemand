"""Keep docs/DATABASE_DESIGN.md in step with the real schema."""

import re


def test_every_table_and_view_is_documented_and_nothing_extra(conn, project_root):
    doc = (project_root / "docs" / "DATABASE_DESIGN.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `([a-z_]+)` \|", doc, flags=re.M))
    actual = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'")}
    assert actual - documented == set(), "undocumented"
    assert documented - actual == set(), "documented but missing"


def test_doc_states_current_schema_version(conn, project_root):
    doc = (project_root / "docs" / "DATABASE_DESIGN.md").read_text(encoding="utf-8")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    assert f"(schema version {version})" in doc.splitlines()[0]


def test_generated_column_reference_matches_the_schema(conn, project_root):
    """§9 of the design document is generated from a real database (scripts/schema_doc.py --write)."""
    from smartshop.db.schema_doc import END, START, render_markdown
    doc = (project_root / "docs" / "DATABASE_DESIGN.md").read_text(encoding="utf-8")
    section = doc.split(START, 1)[1].split(END, 1)[0].strip()
    assert section == render_markdown(conn).strip(), "run: python scripts/schema_doc.py --write"
