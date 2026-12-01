"""Manual sales entry: one source per item-month, aggregation, conflicts, corrections, audit."""

import sqlite3
from datetime import date

import pytest

from smartshop.core.errors import NotFoundError, ValidationError
from smartshop.services import inventory_service as inv
from smartshop.services import sales_service as sales
from smartshop.services.sales_service import SourceConflictError
from tests.unit.services.conftest import audit_actions, count

TODAY = date(2026, 10, 12)


def series(conn, variant):
    return [(r["month"], r["quantity"], r["source"]) for r in sales.monthly_series(conn, variant)]


# ---------------------------------------------------------------- aggregation
def test_transactions_are_summed_per_month(conn, shop):
    for d, q in [("2026-08-01", 3), ("2026-08-15", 4), ("2026-09-02", 5)]:
        sales.add_transaction(conn, shop["blue"], d, q, today=TODAY)
    assert series(conn, shop["blue"]) == [("2026-08", 7, "TRANSACTIONS"), ("2026-09", 5, "TRANSACTIONS")]
    state = sales.month_state(conn, shop["blue"], "2026-08")
    assert (state.source, state.quantity, state.transaction_count) == ("TRANSACTIONS", 7, 2)


def test_monthly_total_create_edit_and_unchanged(conn, shop):
    assert sales.set_monthly_total(conn, shop["blue"], "2026-05", 40, today=TODAY)["action"] == "created"
    assert sales.set_monthly_total(conn, shop["blue"], "May-2026", 42, today=TODAY) == {
        "action": "updated", "before": 40, "quantity": 42}
    assert sales.set_monthly_total(conn, shop["blue"], "2026-05", 42, today=TODAY)["action"] == "unchanged"
    assert series(conn, shop["blue"]) == [("2026-05", 42, "MONTHLY_TOTAL")]
    assert audit_actions(conn, "monthly_sales_total") == ["CREATE", "UPDATE"]


def test_zero_month_is_valid_data(conn, shop):
    sales.set_monthly_total(conn, shop["blue"], "2026-06", 0, today=TODAY)
    assert series(conn, shop["blue"]) == [("2026-06", 0, "MONTHLY_TOTAL")]


# ---------------------------------------------------------------- the critical rule
def test_monthly_total_refused_when_month_has_transactions(conn, shop):
    sales.add_transaction(conn, shop["blue"], "2026-08-01", 3, today=TODAY)
    sales.add_transaction(conn, shop["blue"], "2026-08-15", 4, today=TODAY)
    with pytest.raises(SourceConflictError) as exc:
        sales.set_monthly_total(conn, shop["blue"], "2026-08", 100, today=TODAY)
    assert "August 2026 for GP-BLU-05 already has 2 dated sale(s) totalling 7" in str(exc.value)
    assert series(conn, shop["blue"]) == [("2026-08", 7, "TRANSACTIONS")]      # never 107
    assert count(conn, "monthly_sales_total") == 0


def test_transaction_refused_when_month_has_total(conn, shop):
    sales.set_monthly_total(conn, shop["blue"], "2026-08", 100, today=TODAY)
    with pytest.raises(SourceConflictError, match="already has a monthly total of 100"):
        sales.add_transaction(conn, shop["blue"], "2026-08-20", 5, today=TODAY)
    assert series(conn, shop["blue"]) == [("2026-08", 100, "MONTHLY_TOTAL")]   # never 105


def test_database_trigger_is_a_second_safety_net(conn, shop):
    sales.set_monthly_total(conn, shop["blue"], "2026-08", 100, today=TODAY)
    with pytest.raises(sqlite3.IntegrityError, match="D-006"):
        conn.execute("INSERT INTO sales_transaction (variant_id, sale_date, quantity) VALUES (?, '2026-08-02', 1)",
                     (shop["blue"],))


def test_other_variant_or_month_unaffected(conn, shop):
    sales.set_monthly_total(conn, shop["blue"], "2026-08", 100, today=TODAY)
    sales.add_transaction(conn, shop["black"], "2026-08-02", 2, today=TODAY)
    sales.add_transaction(conn, shop["blue"], "2026-09-02", 2, today=TODAY)


def test_replace_month_with_total_voids_sales_explicitly(conn, shop):
    sales.add_transaction(conn, shop["blue"], "2026-08-01", 3, today=TODAY)
    sales.add_transaction(conn, shop["blue"], "2026-08-15", 4, today=TODAY)
    assert sales.replace_month_with_total(conn, shop["blue"], "2026-08", 9, "Bill book shows 9", today=TODAY) == 2
    assert series(conn, shop["blue"]) == [("2026-08", 9, "MONTHLY_TOTAL")]
    voided = [t for t in sales.list_transactions(conn, include_voided=True) if t["voided_at"]]
    assert len(voided) == 2 and all("Month replaced by total" in t["void_reason"] for t in voided)


def test_clearing_total_allows_dated_sales(conn, shop):
    sales.set_monthly_total(conn, shop["blue"], "2026-08", 100, today=TODAY)
    with pytest.raises(ValidationError, match="Reason"):
        sales.clear_monthly_total(conn, shop["blue"], "2026-08", "")
    sales.clear_monthly_total(conn, shop["blue"], "2026-08", "Will enter daily bills instead")
    sales.add_transaction(conn, shop["blue"], "2026-08-20", 5, today=TODAY)
    assert series(conn, shop["blue"]) == [("2026-08", 5, "TRANSACTIONS")]
    assert "DELETE" in audit_actions(conn, "monthly_sales_total")


# ---------------------------------------------------------------- corrections keep history
def test_void_keeps_history_and_frees_the_month(conn, shop):
    r = sales.add_transaction(conn, shop["blue"], "2026-08-01", 3, today=TODAY)
    sales.void_transaction(conn, r.transaction_id, "Entered for wrong item")
    assert series(conn, shop["blue"]) == []
    assert count(conn, "sales_transaction") == 1                         # still there, voided
    sales.set_monthly_total(conn, shop["blue"], "2026-08", 10, today=TODAY)   # month now free
    with pytest.raises(ValidationError, match="already voided"):
        sales.void_transaction(conn, r.transaction_id, "again")


def test_sales_cannot_be_edited_or_deleted_directly(conn, shop):
    r = sales.add_transaction(conn, shop["blue"], "2026-08-01", 3, today=TODAY)
    with pytest.raises(sqlite3.IntegrityError, match="voiding"):
        conn.execute("UPDATE sales_transaction SET quantity = 30 WHERE id = ?", (r.transaction_id,))
    with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
        conn.execute("DELETE FROM sales_transaction WHERE id = ?", (r.transaction_id,))


def test_correction_is_void_plus_new_entry(conn, shop):
    r = sales.add_transaction(conn, shop["blue"], "2026-08-01", 3, today=TODAY)
    new = sales.correct_transaction(conn, r.transaction_id, "Typed 3 instead of 13", quantity=13, today=TODAY)
    assert series(conn, shop["blue"]) == [("2026-08", 13, "TRANSACTIONS")]
    old = [t for t in sales.list_transactions(conn, include_voided=True) if t["id"] == r.transaction_id][0]
    assert old["voided_at"] and "Corrected: Typed 3 instead of 13" in old["void_reason"]
    assert "CORRECTS" in audit_actions(conn, "sales_transaction", new.transaction_id)


def test_stock_reduction_and_restoration(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-07-01")
    r = sales.add_transaction(conn, shop["blue"], "2026-08-01", 5, reduce_stock=True, today=TODAY)
    assert inv.current_stock(conn, shop["blue"]) == 45
    new = sales.correct_transaction(conn, r.transaction_id, "was 4", quantity=4, today=TODAY)
    assert inv.current_stock(conn, shop["blue"]) == 46            # +5 restored, -4 new
    sales.void_transaction(conn, new.transaction_id, "sale cancelled by customer")
    assert inv.current_stock(conn, shop["blue"]) == 50


def test_sale_without_stock_reduction_leaves_stock(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 50, "2026-07-01")
    sales.add_transaction(conn, shop["blue"], "2026-08-01", 5, today=TODAY)
    assert inv.current_stock(conn, shop["blue"]) == 50


def test_negative_stock_warns(conn, shop):
    r = sales.add_transaction(conn, shop["blue"], "2026-08-01", 5, reduce_stock=True, today=TODAY)
    assert any("below zero" in w for w in r.warnings)


# ---------------------------------------------------------------- validation and duplicates
@pytest.mark.parametrize("kwargs, field", [
    (dict(sale_date="2026-13-01", quantity=1), "Sale date"), (dict(sale_date="2026-10-13", quantity=1), "Sale date"),
    (dict(sale_date="2026-08-01", quantity=0), "Quantity"), (dict(sale_date="2026-08-01", quantity=-2), "Quantity"),
    (dict(sale_date="2026-08-01", quantity="2.5"), "Quantity"),
    (dict(sale_date="2026-08-01", quantity=1, unit_price_paise=-1), "Unit price"),
])
def test_invalid_transactions(conn, shop, kwargs, field):
    with pytest.raises(ValidationError) as exc:
        sales.add_transaction(conn, shop["blue"], today=TODAY, **kwargs)
    assert exc.value.field.startswith(field)
    assert count(conn, "sales_transaction") == 0


@pytest.mark.parametrize("month", ["2026-11", "2026-13", "", "next month"])
def test_invalid_or_future_months(conn, shop, month):
    with pytest.raises(ValidationError, match="Month"):
        sales.set_monthly_total(conn, shop["blue"], month, 5, today=TODAY)


def test_missing_variant(conn):
    with pytest.raises(NotFoundError):
        sales.add_transaction(conn, 999, "2026-08-01", 1, today=TODAY)
    with pytest.raises(NotFoundError):
        sales.set_monthly_total(conn, 999, "2026-08", 1, today=TODAY)


def test_duplicate_submission_records_once(conn, shop):
    a = sales.add_transaction(conn, shop["blue"], "2026-08-01", 5, submission_key="sale-form-1", today=TODAY)
    b = sales.add_transaction(conn, shop["blue"], "2026-08-01", 5, submission_key="sale-form-1", today=TODAY)
    assert b.duplicate and a.transaction_id == b.transaction_id
    assert series(conn, shop["blue"]) == [("2026-08", 5, "TRANSACTIONS")]


def test_identical_separate_sale_allowed_with_warning(conn, shop):
    sales.add_transaction(conn, shop["blue"], "2026-08-01", 5, today=TODAY)
    r = sales.add_transaction(conn, shop["blue"], "2026-08-01", 5, today=TODAY)
    assert any("identical sale" in w for w in r.warnings)
    assert series(conn, shop["blue"]) == [("2026-08", 10, "TRANSACTIONS")]
