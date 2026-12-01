"""Phase 10 security checks (ACCEPTANCE_CRITERIA P10).

1. SQL safety. Every SQL statement is a constant string with `?` placeholders, except for a small,
   reviewed list of call sites. Those build SQL only from constant fragments, whitelisted
   table or column names, or `?` placeholder lists. A NEW dynamic call site makes this test fail
   on purpose, so that someone reviews it and adds it to the list below.
2. User text cannot change a query: search inputs containing quotes, SQL comments and LIKE
   wildcards are matched literally.
3. Repository hygiene: git tracks no databases, logs, shop data or secret files.
"""

from __future__ import annotations

import ast
import shutil
import subprocess

import pytest

from smartshop.services import audit_service as aud
from smartshop.services import catalogue_service as cat
from smartshop.services import supplier_service as sup

# (file relative to smartshop/, function) -> why the dynamic part is safe. Reviewed in Phase 10.
REVIEWED_DYNAMIC_SQL = {
    ("db/backup.py", "summarize"): "table names come from the constant SUMMARY_TABLES tuple",
    ("db/connection.py", "connect"): "integer constant BUSY_TIMEOUT_MS",
    ("db/connection.py", "transaction"): "savepoint name generated internally (sp_<counter>)",
    ("db/migrate.py", "migrate"): "packaged migration files, checksum-verified",
    ("db/schema_doc.py", "render_markdown"): "table and index names read from sqlite_master of the database itself",
    ("db/repositories/_util.py", "update_columns"): "columns checked against the caller's frozenset whitelist",
    ("db/repositories/_util.py", "count_where"): "table/column pairs are constants in the calling repository",
    ("db/repositories/audit.py", "history"): "constant fragments + ? placeholders",
    ("db/repositories/audit.py", "search"): "constant WHERE fragments + ? placeholders",
    ("db/repositories/catalogue.py", "search_variants"): "constant fragments, IN (?,?…) placeholders",
    ("db/repositories/forecasts.py", "variants_for_forecasting"): "constant fragments + ? placeholders",
    ("db/repositories/inventory.py", "all_movements"): "constant WHERE fragments + ? placeholders",
    ("db/repositories/inventory.py", "all_counts"): "constant WHERE fragments + ? placeholders",
    ("db/repositories/purchases.py", "list_purchases"): "constant fragments + ? placeholders",
    ("db/repositories/purchases.py", "all_purchase_lines"): "constant WHERE fragments + ? placeholders",
    ("db/repositories/sales.py", "list_transactions"): "constant fragments + ? placeholders",
    ("db/repositories/sales.py", "list_totals"): "constant fragments + ? placeholders",
    ("db/repositories/sales.py", "monthly_series"): "constant fragments + ? placeholders",
    ("db/repositories/suppliers.py", "list_suppliers"): "constant fragments + ? placeholders",
    ("db/repositories/suppliers.py", "offers_for_variant"): "constant SQL expression UNIT_CASH_SQL",
}
EXECUTE = {"execute", "executemany", "executescript"}


def _is_constant_sql(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) \
        and _is_constant_sql(node.left) and _is_constant_sql(node.right)


def _dynamic_sql_sites(root):
    sites = set()
    for f in sorted((root / "smartshop").rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for n in ast.walk(fn):
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in EXECUTE
                        and n.args and not _is_constant_sql(n.args[0])):
                    sites.add((f.relative_to(root / "smartshop").as_posix(), fn.name))
    return sites


def test_every_dynamic_sql_site_has_been_reviewed(project_root):
    sites = _dynamic_sql_sites(project_root)
    assert sites - set(REVIEWED_DYNAMIC_SQL) == set(), "new dynamic SQL: review it, then add it to the list"
    assert set(REVIEWED_DYNAMIC_SQL) - sites == set(), "stale entries: remove them from the list"


def test_no_percent_or_format_sql_anywhere(project_root):
    """`%` formatting and str.format() are never used to build SQL."""
    bad = []
    for f in sorted((project_root / "smartshop").rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in EXECUTE and n.args:
                sql = n.args[0]
                if isinstance(sql, ast.BinOp) and isinstance(sql.op, ast.Mod):
                    bad.append(f"{f.name}:{n.lineno} uses %")
                if isinstance(sql, ast.Call) and isinstance(sql.func, ast.Attribute) and sql.func.attr == "format":
                    bad.append(f"{f.name}:{n.lineno} uses .format()")
    assert bad == []


def test_update_columns_refuses_unlisted_columns(conn):
    from smartshop.db.repositories._util import update_columns
    with pytest.raises(ValueError, match="not updatable"):
        update_columns(conn, "variant", 1, {"sku = 'x'; --": 1}, frozenset({"label"}))


HOSTILE = ["' OR 1=1 --", "%", "_", "\\", "x'); DROP TABLE variant; --", '" OR ""="']


@pytest.mark.parametrize("text", HOSTILE)
def test_hostile_search_text_is_matched_literally(conn, text):
    pid = cat.create_product(conn, cat.create_category(conn, "Pens"), "Pen")
    cat.create_variant(conn, pid, "P-1", "Blue", 0.01)
    assert cat.search_variants(conn, text) == [], "nothing in the catalogue contains this text"
    raw = conn.execute("SELECT id, entity, action, COALESCE(reason, '') || COALESCE(before_json, '') || "
                       "COALESCE(after_json, '') AS blob FROM audit_log").fetchall()
    literal = {r["id"] for r in raw if text.casefold() in (r["entity"] + r["action"] + r["blob"]).casefold()}
    assert {r["id"] for r in aud.search(conn, text=text)} == literal, "audit search = plain substring match"
    assert conn.execute("SELECT COUNT(*) FROM variant").fetchone()[0] == 1, "table still intact"


def test_hostile_text_is_stored_verbatim(conn):
    name = "x'); DROP TABLE supplier; --"
    sid = sup.create_supplier(conn, name)
    assert sup.get_supplier(conn, sid)["name"] == name
    assert [s["name"] for s in sup.list_suppliers(conn)] == [name]


FORBIDDEN_TRACKED = (".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".db-journal", ".partial", ".log", ".env",
                     ".pem", ".key", "secrets.toml")


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_git_tracks_no_databases_data_or_secrets(project_root):
    if not (project_root / ".git").exists():
        pytest.skip("not a git checkout (e.g. the extracted release ZIP)")
    files = subprocess.run(["git", "ls-files"], cwd=project_root, capture_output=True, text=True,
                           check=True).stdout.splitlines()
    assert files, "git ls-files returned nothing"
    bad = [f for f in files if f.lower().endswith(FORBIDDEN_TRACKED)
           or f.startswith(("data/real/", "data/demo/", "data/test/"))]
    assert bad == []
