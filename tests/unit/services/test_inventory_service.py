"""Stock adjustments, physical counts, reconciliation, duplicate submissions, audit."""

import sqlite3

import pytest

from smartshop.core.errors import NotFoundError, ValidationError
from smartshop.services import inventory_service as inv
from smartshop.services import purchase_service as pur
from tests.unit.services.conftest import audit_actions, count


def test_opening_stock_once_only(conn, shop):
    r = inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    assert r.stock_after == 50
    with pytest.raises(ValidationError, match="use a stock count"):
        inv.record_opening_stock(conn, shop["blue"], 10, "2026-01-02")


def test_adjustment_requires_meaningful_reason(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    for bad in ("", "  ", "x"):
        with pytest.raises(ValidationError, match="Reason"):
            inv.adjust_stock(conn, shop["blue"], -2, bad, "2026-01-05")
    r = inv.adjust_stock(conn, shop["blue"], -2, "Damaged in rain", "2026-01-05")
    assert r.stock_after == 48
    [event] = [e for e in conn.execute("SELECT action, reason FROM audit_log WHERE entity='stock_movement' "
                                       "AND action='ADJUST'")]
    assert tuple(event) == ("ADJUST", "Damaged in rain")


@pytest.mark.parametrize("qty", [0, "two", 2.5])
def test_invalid_adjustment_quantities(conn, shop, qty):
    with pytest.raises(ValidationError):
        inv.adjust_stock(conn, shop["blue"], qty, "testing", "2026-01-05")


def test_adjustment_cannot_make_stock_negative(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 3, "2026-01-01")
    with pytest.raises(ValidationError, match="negative"):
        inv.adjust_stock(conn, shop["blue"], -4, "lost", "2026-01-05")
    assert inv.current_stock(conn, shop["blue"]) == 3


def test_future_dates_and_missing_variant_rejected(conn, shop):
    with pytest.raises(ValidationError, match="future"):
        inv.adjust_stock(conn, shop["blue"], 1, "found one", "2999-01-01")
    with pytest.raises(NotFoundError):
        inv.adjust_stock(conn, 999, 1, "found one", "2026-01-01")


def test_duplicate_adjustment_submission_applied_once(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    first = inv.adjust_stock(conn, shop["blue"], -5, "Used for shop display", "2026-01-05", submission_key="form-123")
    second = inv.adjust_stock(conn, shop["blue"], -5, "Used for shop display", "2026-01-05", submission_key="form-123")
    assert second.duplicate and second.movement_id == first.movement_id
    assert inv.current_stock(conn, shop["blue"]) == 45
    assert audit_actions(conn, "stock_movement").count("ADJUST") == 1


def test_stock_count_reconciles_difference_with_reason(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    r = inv.record_stock_count(conn, shop["blue"], 46, "2026-02-01", "4 found broken during count")
    assert (r.system_qty, r.counted_qty, r.difference) == (50, 46, -4)
    assert inv.current_stock(conn, shop["blue"]) == 46
    m = conn.execute("SELECT kind, qty_change, stock_count_id FROM stock_movement WHERE id = ?", (r.movement_id,)).fetchone()
    assert tuple(m) == ("RECONCILIATION", -4, r.count_id)
    assert audit_actions(conn, "stock_count") == ["COUNT"]


def test_matching_count_records_no_movement_and_needs_no_reason(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    r = inv.record_stock_count(conn, shop["blue"], 50, "2026-02-01")
    assert r.difference == 0 and r.movement_id is None
    assert count(conn, "stock_movement") == 1


def test_count_difference_without_reason_rejected(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    with pytest.raises(ValidationError, match="Reason"):
        inv.record_stock_count(conn, shop["blue"], 40, "2026-02-01", "")
    assert count(conn, "stock_count") == 0


def test_count_uses_ledger_as_of_count_date(conn, shop):
    """A movement dated after the count must not distort the comparison."""
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    inv.adjust_stock(conn, shop["blue"], -10, "School order delivered", "2026-03-01")
    r = inv.record_stock_count(conn, shop["blue"], 48, "2026-02-15", "2 missing at count")
    assert r.system_qty == 50 and r.difference == -2
    assert inv.current_stock(conn, shop["blue"]) == 38      # 50 - 2 - 10


def test_counts_must_be_in_date_order(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    inv.record_stock_count(conn, shop["blue"], 50, "2026-03-01")
    with pytest.raises(ValidationError, match="later count already exists"):
        inv.record_stock_count(conn, shop["blue"], 49, "2026-02-01", "late entry")


def test_duplicate_count_submission_applied_once(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    a = inv.record_stock_count(conn, shop["blue"], 47, "2026-02-01", "shrinkage", submission_key="count-1")
    b = inv.record_stock_count(conn, shop["blue"], 47, "2026-02-01", "shrinkage", submission_key="count-1")
    assert b.duplicate and b.count_id == a.count_id and b.movement_id == a.movement_id
    assert inv.current_stock(conn, shop["blue"]) == 47
    assert count(conn, "stock_count") == 1


def test_negative_count_rejected(conn, shop):
    with pytest.raises(ValidationError, match="at least 0"):
        inv.record_stock_count(conn, shop["blue"], -1, "2026-02-01", "typo")


def test_ledger_history_cannot_be_edited_or_deleted(conn, shop):
    r = inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE stock_movement SET qty_change = 500 WHERE id = ?", (r.movement_id,))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM stock_movement WHERE id = ?", (r.movement_id,))


def test_reconciliation_movement_requires_a_count(conn, shop):
    with pytest.raises(sqlite3.IntegrityError, match="must reference a stock_count"):
        conn.execute("INSERT INTO stock_movement (variant_id, movement_date, qty_change, kind, reason) "
                     "VALUES (?, '2026-01-01', 3, 'RECONCILIATION', 'manual')", (shop["blue"],))


def test_movement_history_running_balance(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-01-01")
    inv.adjust_stock(conn, shop["blue"], -5, "damaged", "2026-01-10")
    p = pur.create_purchase(conn, shop["erode"], "2026-01-12",
                            [{"variant_id": shop["blue"], "quantity": 20, "actual_unit_cost_paise": 820, "gst_rate_bp": 1800}])
    pur.receive_purchase(conn, p.purchase_id, "2026-01-15")
    inv.record_stock_count(conn, shop["blue"], 63, "2026-01-31", "two unaccounted")
    hist = inv.movement_history(conn, shop["blue"])
    assert [(h["kind"], h["qty_change"], h["balance"]) for h in hist] == [
        ("OPENING", 50, 50), ("ADJUSTMENT", -5, 45), ("PURCHASE_RECEIPT", 20, 65), ("RECONCILIATION", -2, 63)]
    assert inv.count_history(conn, shop["blue"])[0]["difference"] == -2
