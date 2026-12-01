"""Purchase plans from the database: inputs, temporary values, cost basis, GST, overrides, metadata."""

import sqlite3
from datetime import date

import pytest

from smartshop.core.errors import ValidationError
from smartshop.optimization import ALGORITHM_VERSION
from smartshop.services import catalogue_service as cat
from smartshop.services import forecast_service as fs
from smartshop.services import inventory_service as inv
from smartshop.services import purchase_service as pur
from smartshop.services import recommendation_service as rs
from smartshop.services import sales_service as sales
from smartshop.services import settings_service as st
from smartshop.services import supplier_service as sup
from smartshop.services.recommendation_service import OverrideViolationError, PlanOptions
from tests.unit.services.conftest import audit_actions


def last_months(n):
    t = date.today()
    out = []
    for k in range(n, 0, -1):
        m = t.year * 12 + t.month - 1 - k
        out.append(f"{m // 12:04d}-{m % 12 + 1:02d}")
    return out


@pytest.fixture
def ready(conn, shop):
    """Blue gel pen: steady 60/month, stock 20, safety 20, offer ₹8.50 + 18 % GST, packs of 10 (min 2), lead 3 days.
    Black gel pen: sells but has NO supplier offer."""
    for m in last_months(12):
        sales.set_monthly_total(conn, shop["blue"], m, 60)
        sales.set_monthly_total(conn, shop["black"], m, 20)
    inv.record_opening_stock(conn, shop["blue"], 20, "2020-01-01")
    st.update_settings(conn, storage_capacity_litres=100, default_budget_paise=1_000_000)
    fs.run_forecast(conn)
    return shop


def line(plan, sku):
    return next(ln for ln in plan["lines"] if ln["sku"] == sku)


def test_plan_from_forecast_with_explanations_and_metadata(conn, ready):
    res = rs.create_plan(conn)
    plan = rs.get_plan(conn, res.run_id)
    blue, black = line(plan, "GP-BLU-05"), line(plan, "GP-BLK-05")
    # cover = 3/30.44 + 1 = 1.0986 months → demand 65.9; target = ceil(65.9 + 20) = 86; need 66 → 7 packs of 10
    assert (blue["target_qty"], blue["need_qty"], blue["original_packs"], blue["original_qty"]) == (86, 66, 7, 70)
    assert blue["urgency"] == "CRITICAL" and blue["reason_code"] == "FULL_TARGET"
    assert blue["original_excl_paise"] == 59500 and blue["original_gst_paise"] == 10710      # 70 × ₹8.50, 18 %
    assert blue["original_cash_paise"] == 70210 and blue["cost_source"] == "ESTIMATE_PRICE_LIST"
    assert black["reason_code"] == "NO_SUPPLIER" and black["original_packs"] == 0 and black in plan["unmet"]
    assert plan["algorithm_version"] == ALGORITHM_VERSION and len(plan["input_sha256"]) == 64
    assert plan["settings"]["budget_paise"] == 1_000_000 and plan["forecast_run_id"] == fs.latest_run_id(conn)
    assert plan["created_at"].endswith("Z") and plan["effective_violations"] == []
    assert blue["inputs"]["stock"] == 20 and blue["inputs"]["forecast"][0] == pytest.approx(60)    # snapshot
    assert "Target = ceil(" in blue["explanation"] and "Erode Wholesale" in blue["explanation"]
    assert audit_actions(conn, "recommendation_run") == ["PLAN"]


def test_requires_a_forecast(conn, shop):
    with pytest.raises(ValidationError, match="run a forecast first"):
        rs.create_plan(conn)


def test_temporary_plan_values_do_not_change_saved_settings(conn, ready):
    before = st.get_settings(conn)
    res = rs.create_plan(conn, PlanOptions(budget_paise=30_000, storage_capacity_litres=1, review_period_months=2,
                                          safety_stock_overrides={ready["blue"]: 0}))
    assert st.get_settings(conn) == before
    plan = rs.get_plan(conn, res.run_id)
    assert plan["budget_paise"] == 30_000 and plan["storage_capacity_litres"] == 1
    assert plan["settings"]["safety_stock_overrides"] == {str(ready["blue"]): 0}
    assert plan["totals"]["original_budget_paise"] <= 30_000 and plan["totals"]["original_litres"] <= plan["storage_free_litres"]


def test_budget_and_storage_enforced_from_saved_plan(conn, ready):
    plan = rs.get_plan(conn, rs.create_plan(conn, PlanOptions(budget_paise=25_000)).run_id)
    blue = line(plan, "GP-BLU-05")
    assert blue["original_packs"] == 2 and blue["reason_code"] == "PARTIAL_BUDGET"     # 2 packs = ₹200.60
    assert plan["totals"]["original_budget_paise"] == 20060


def test_zero_budget_plan_reports_unmet(conn, ready):
    plan = rs.get_plan(conn, rs.create_plan(conn, PlanOptions(budget_paise=0)).run_id)
    assert plan["totals"]["original_cash_paise"] == 0
    assert {ln["sku"] for ln in plan["unmet"]} == {"GP-BLU-05", "GP-BLK-05"}
    assert line(plan, "GP-BLU-05")["reason_code"] == "NONE_BUDGET"


def test_price_including_gst(conn, ready):
    sup.update_offer(conn, ready["offer_blue_erode"], unit_cost_paise=1003, price_includes_gst=True)
    blue = line(rs.get_plan(conn, rs.create_plan(conn).run_id), "GP-BLU-05")
    assert blue["price_basis"] == "INCL"
    assert (blue["original_cash_paise"], blue["original_gst_paise"], blue["original_excl_paise"]) == (70210, 10710, 59500)


def test_gst_can_be_left_out_of_the_budget(conn, ready):
    plan = rs.get_plan(conn, rs.create_plan(conn, PlanOptions(include_gst=False)).run_id)
    blue = line(plan, "GP-BLU-05")
    assert blue["original_budget_paise"] == blue["original_excl_paise"] == 59500


def test_cost_basis_last_actual_and_fallback(conn, ready):
    rs_plan = lambda: line(rs.get_plan(conn, rs.create_plan(conn, PlanOptions(cost_basis="LAST_ACTUAL")).run_id),  # noqa: E731
                           "GP-BLU-05")
    assert rs_plan()["cost_source"].startswith("ESTIMATE_PRICE_LIST (no purchase history")
    pur.create_purchase(conn, ready["erode"], date.today(),
                        [{"variant_id": ready["blue"], "quantity": 20, "actual_unit_cost_paise": 800, "gst_rate_bp": 1800}])
    blue = rs_plan()
    assert blue["cost_source"].startswith("ACTUAL_LAST_PURCHASE") and blue["unit_cost_paise_snapshot"] == 800


def test_plan_specific_price_override(conn, ready):
    opts = PlanOptions(unit_price_overrides={ready["blue"]: (700, "EXCL", 1200)})
    blue = line(rs.get_plan(conn, rs.create_plan(conn, opts).run_id), "GP-BLU-05")
    assert blue["cost_source"] == "PLAN_OVERRIDE" and blue["unit_cost_paise_snapshot"] == 700
    assert sup.offers_for_variant(conn, ready["blue"])[0]["unit_cost_paise"] == 850      # saved price untouched


def test_paused_and_discontinued_items(conn, ready):
    cat.set_variant_status(conn, ready["blue"], "PAUSED", "supplier strike")
    cat.set_variant_status(conn, ready["black"], "DISCONTINUED", "dropped")
    plan = rs.get_plan(conn, rs.create_plan(conn).run_id)
    assert line(plan, "GP-BLU-05")["reason_code"] == "ITEM_PAUSED"
    assert line(plan, "GP-BLK-05")["reason_code"] == "ITEM_DISCONTINUED"
    assert plan["totals"]["original_cash_paise"] == 0


# ---------------------------------------------------------------- owner overrides
def test_override_preserves_original_and_is_audited(conn, ready):
    plan = rs.get_plan(conn, rs.create_plan(conn).run_id)
    blue = line(plan, "GP-BLU-05")
    assert rs.set_override(conn, blue["line_id"], 4, "Shelf space for exam stock") == []
    after = line(rs.get_plan(conn, plan["id"]), "GP-BLU-05")
    assert (after["original_packs"], after["override_packs"], after["effective_packs"]) == (7, 4, 4)
    assert after["override_reason"] == "Shelf space for exam stock"
    rs.set_override(conn, blue["line_id"], 5, "Changed my mind")
    rs.clear_override(conn, blue["line_id"], "Back to the recommendation")
    assert line(rs.get_plan(conn, plan["id"]), "GP-BLU-05")["effective_packs"] == 7
    assert audit_actions(conn, "recommendation_override", blue["line_id"]) == ["OVERRIDE", "OVERRIDE", "CLEAR"]
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute("UPDATE recommendation_line SET recommended_packs = 1 WHERE id = ?", (blue["line_id"],))


def test_override_beyond_budget_needs_explicit_acceptance(conn, ready):
    plan = rs.get_plan(conn, rs.create_plan(conn, PlanOptions(budget_paise=25_000)).run_id)
    blue = line(plan, "GP-BLU-05")
    with pytest.raises(OverrideViolationError, match="exceeds the budget"):
        rs.set_override(conn, blue["line_id"], 5, "Festival rush")
    assert line(rs.get_plan(conn, plan["id"]), "GP-BLU-05")["override_packs"] is None
    msgs = rs.set_override(conn, blue["line_id"], 5, "Festival rush", accept_violations=True)
    after = rs.get_plan(conn, plan["id"])
    assert any("exceeds the budget" in m for m in msgs) and after["effective_violations"] == msgs
    assert line(after, "GP-BLU-05")["override_violations"] == msgs          # stored with the override
    rs.finalise(conn, plan["id"])                                            # accepted violations allow finalising


def test_override_below_minimum_order_needs_acceptance(conn, ready):
    blue = line(rs.get_plan(conn, rs.create_plan(conn).run_id), "GP-BLU-05")
    with pytest.raises(OverrideViolationError, match="below the supplier minimum"):
        rs.set_override(conn, blue["line_id"], 1, "Only need a few")


def test_override_for_item_without_supplier_is_always_refused(conn, ready):
    black = line(rs.get_plan(conn, rs.create_plan(conn).run_id), "GP-BLK-05")
    with pytest.raises(OverrideViolationError, match="no available supplier"):
        rs.set_override(conn, black["line_id"], 2, "Buy anyway", accept_violations=True)


def test_finalised_and_discarded_plans_are_locked(conn, ready):
    p1 = rs.get_plan(conn, rs.create_plan(conn).run_id)
    rs.finalise(conn, p1["id"])
    blue = line(p1, "GP-BLU-05")
    with pytest.raises(ValidationError, match="finalised"):
        rs.set_override(conn, blue["line_id"], 3, "late change")
    with pytest.raises(sqlite3.IntegrityError, match="DRAFT"):
        conn.execute("INSERT INTO recommendation_override (line_id, override_packs, reason) VALUES (?, 1, 'x')",
                     (blue["line_id"],))
    with pytest.raises(ValidationError, match="already finalised"):
        rs.discard(conn, p1["id"], "oops")
    p2 = rs.create_plan(conn).run_id
    rs.discard(conn, p2, "Budget not approved")
    assert rs.get_plan(conn, p2)["status"] == "DISCARDED"
    with pytest.raises(sqlite3.IntegrityError, match="cannot be edited"):
        conn.execute("UPDATE recommendation_run SET budget_paise = 1 WHERE id = ?", (p2,))


def test_plan_view_uses_snapshot_not_current_stock(conn, ready):
    plan_id = rs.create_plan(conn).run_id
    inv.adjust_stock(conn, ready["blue"], 50, "found a carton")                     # later change
    blue = line(rs.get_plan(conn, plan_id), "GP-BLU-05")
    assert blue["inputs"]["stock"] == 20 and blue["need_qty"] == 66


def test_storage_already_used_counts_stock_and_orders(conn, ready):
    plan = rs.get_plan(conn, rs.create_plan(conn).run_id)
    assert plan["storage_used_before"] == pytest.approx(20 * 0.01)                   # 20 blue pens × 0.01 L
    assert plan["storage_free_litres"] == pytest.approx(100 - 0.2)
