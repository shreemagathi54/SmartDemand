"""Audit history search and coverage; duplicate submissions; all-or-nothing writes when a step fails."""

from datetime import date

import pytest

from smartshop.core.errors import ValidationError
from smartshop.db.repositories import audit as audit_repo
from smartshop.db.repositories import recommendations as rec_repo
from smartshop.services import audit_service as aud
from smartshop.services import catalogue_service as cat
from smartshop.services import forecast_service as fs
from smartshop.services import import_service as imp
from smartshop.services import inventory_service as inv
from smartshop.services import recommendation_service as rs
from smartshop.services import sales_service as sales
from smartshop.services import settings_service as st
from smartshop.services import supplier_service as sup
from tests.unit.services.conftest import count


def last_months(n):
    t = date.today()
    return [f"{(t.year * 12 + t.month - 1 - k) // 12:04d}-{(t.year * 12 + t.month - 1 - k) % 12 + 1:02d}"
            for k in range(n, 0, -1)]


@pytest.fixture
def ready(conn, shop):
    for m in last_months(12):
        sales.set_monthly_total(conn, shop["blue"], m, 60)
    inv.record_opening_stock(conn, shop["blue"], 20, "2020-01-01")
    st.update_settings(conn, storage_capacity_litres=100, default_budget_paise=1_000_000)
    return shop


def test_important_actions_are_in_the_history(conn, ready):
    cat.update_variant(conn, ready["blue"], safety_stock=25)                                   # edit
    inv.adjust_stock(conn, ready["blue"], -3, "Broken nibs")                                   # adjustment
    csv_data = b"sku,date,quantity\nGP-BLU-05,2025-01-05,4\n"
    imp.commit_import(conn, imp.TX, "jan.csv", csv_data)                                       # import
    fs.run_forecast(conn)
    plan = rs.create_plan(conn)
    line = next(ln for ln in rs.get_plan(conn, plan.run_id)["lines"] if ln["sku"] == "GP-BLU-05")
    rs.set_override(conn, line["line_id"], line["effective_packs"] + 1, "Exam rush", accept_violations=True)   # override
    groups = {g: aud.search(conn, group=g) for g in aud.GROUPS}
    assert any("safety_stock: 20 → 25" in r["change"] for r in groups["Edits (catalogue, suppliers, prices, settings)"])
    assert any(r["action"] == "ADJUST" and r["reason"] == "Broken nibs"
               for r in groups["Stock adjustments and counts"])
    assert any(r["action"] == "IMPORT" and "jan.csv" in r["change"] for r in groups["Sales and imports"])
    assert any(r["action"] == "OVERRIDE" and r["reason"] == "Exam rush" for r in groups["Owner overrides"])
    assert {r["action"] for r in groups["Forecasts and plans"]} >= {"FORECAST", "PLAN"}


def test_search_text_dates_newest_first_and_validation(conn, ready):
    inv.adjust_stock(conn, ready["blue"], -1, "Rain damage")
    rows = aud.search(conn, "rain")
    assert len(rows) == 1 and rows[0]["reason"] == "Rain damage"
    all_rows = aud.search(conn)
    assert [r["id"] for r in all_rows] == sorted((r["id"] for r in all_rows), reverse=True)
    today = date.today()
    assert aud.search(conn, date_from=today, date_to=today)
    assert aud.search(conn, date_from="2000-01-01", date_to="2000-01-31") == []
    with pytest.raises(ValidationError, match="after"):
        aud.search(conn, date_from="2026-02-01", date_to="2026-01-01")
    assert aud.search(conn, "100%_") == []                        # LIKE wildcards are matched literally
    assert len(aud.search(conn, limit=2)) == 2


def test_phone_numbers_hidden_in_history(conn, ready):
    sid = sup.create_supplier(conn, "Kovai Traders", "0422 555 1234")
    sup.update_supplier(conn, sid, phone="0422 555 9999")
    rows = aud.search(conn, "Kovai")
    text = " ".join(r["change"] for r in rows)
    assert "0422" not in text and "phone=(hidden)" in text
    upd = aud.search(conn, group="Edits (catalogue, suppliers, prices, settings)")
    assert any("phone: (hidden) → (hidden)" in r["change"] for r in upd)


def test_history_cannot_be_edited_or_deleted(conn, ready):
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE audit_log SET reason = 'x'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM audit_log")


def test_double_submitted_forecast_and_plan_are_saved_once(conn, ready):
    a = fs.run_forecast(conn, submission_key="form-1")
    b = fs.run_forecast(conn, submission_key="form-1")
    assert (a.run_id, a.duplicate, b.run_id, b.duplicate) == (1, False, 1, True)
    assert (b.tested, b.untested, b.no_data) == (a.tested, a.untested, a.no_data)
    assert count(conn, "forecast_run") == 1
    assert fs.run_forecast(conn, submission_key="form-2").run_id == 2      # a new form submission is a new run
    p = rs.create_plan(conn, submission_key="plan-1")
    q = rs.create_plan(conn, submission_key="plan-1")
    assert q.duplicate and q.run_id == p.run_id and (q.buying, q.unmet, q.total_budget_paise) == \
        (p.buying, p.unmet, p.total_budget_paise)
    assert count(conn, "recommendation_run") == 1
    assert len(audit_repo.history(conn, "recommendation_run")) == 1


def test_failed_plan_save_leaves_nothing_behind(conn, ready, monkeypatch):
    fs.run_forecast(conn)
    before = {t: count(conn, t) for t in ("recommendation_run", "recommendation_line", "audit_log")}
    calls = {"n": 0}
    real = rec_repo.insert_line

    def fail_on_second(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("simulated crash half-way through saving the plan")
        return real(*args, **kwargs)
    monkeypatch.setattr(rec_repo, "insert_line", fail_on_second)
    with pytest.raises(RuntimeError, match="half-way"):
        rs.create_plan(conn)
    assert {t: count(conn, t) for t in before} == before            # no run, no first line, no audit row


def test_failed_import_leaves_nothing_behind(conn, ready, monkeypatch):
    before = {t: count(conn, t) for t in ("sales_transaction", "import_batch", "audit_log")}
    real = audit_repo.record

    def fail_on_import(c, entity, *a, **k):
        if entity == "import_batch":
            raise RuntimeError("simulated crash at the end of the import")
        return real(c, entity, *a, **k)
    monkeypatch.setattr(audit_repo, "record", fail_on_import)
    data = b"sku,date,quantity\n" + b"".join(f"GP-BLU-05,2025-0{m}-0{d},{d}\n".encode() for m in (1, 2) for d in (1, 2, 3))
    with pytest.raises(RuntimeError, match="end of the import"):
        imp.commit_import(conn, imp.TX, "six.csv", data)
    assert {t: count(conn, t) for t in before} == before            # all 6 rows rolled back with the batch


def test_duplicate_found_inside_the_write_lock(conn, ready, monkeypatch):
    """Two near-simultaneous requests: the first look-up misses (the other request has not saved yet), the
    check repeated inside the transaction must still find the saved run instead of inserting a second one."""
    from smartshop.db.repositories import forecasts as fc_repo
    first = fs.run_forecast(conn, submission_key="race")
    plan = rs.create_plan(conn, submission_key="race-plan")
    for repo_mod, call in ((fc_repo, lambda: fs.run_forecast(conn, submission_key="race")),
                           (rec_repo, lambda: rs.create_plan(conn, submission_key="race-plan"))):
        real = repo_mod.find_run_by_submission
        state = {"calls": 0}

        def miss_once(c, key, real=real, state=state):
            state["calls"] += 1
            return None if state["calls"] == 1 else real(c, key)
        monkeypatch.setattr(repo_mod, "find_run_by_submission", miss_once)
        again = call()
        assert again.duplicate and state["calls"] == 2
        monkeypatch.undo()
    assert count(conn, "forecast_run") == 1 and count(conn, "recommendation_run") == 1
    assert first.run_id == 1 and plan.run_id == 1
