"""GST and cost calculations in paise, both price bases; SQL view agrees with Python."""

import random

import pytest

from smartshop.optimization.costing import EXCL, INCL, line_cost, round_half_up_div, unit_budget_paise


def test_round_half_up():
    assert [round_half_up_div(n, 10) for n in (14, 15, 16, 25)] == [1, 2, 2, 3]
    with pytest.raises(ValueError):
        round_half_up_div(-1, 10)


def test_exclusive_price_adds_gst():
    c = line_cost(10, 850, 1800, EXCL)                 # 10 × ₹8.50 = ₹85.00; GST 18 % = ₹15.30
    assert (c.excl_paise, c.gst_paise, c.cash_paise) == (8500, 1530, 10030)
    assert c.budget_amount(True) == 10030 and c.budget_amount(False) == 8500


def test_inclusive_price_contains_gst():
    c = line_cost(10, 1003, 1800, INCL)                # ₹100.30 incl. 18 % → GST = 100.30 × 18/118 = ₹15.30
    assert (c.excl_paise, c.gst_paise, c.cash_paise) == (8500, 1530, 10030)


def test_gst_rounded_per_line_not_per_unit():
    # 3 units × ₹0.05 at 5 %: per-unit GST 0.25 p rounds to 0 each, per-line 0.75 p rounds to 1 p
    assert line_cost(3, 5, 500, EXCL).gst_paise == 1


@pytest.mark.parametrize("basis", [EXCL, INCL])
def test_zero_gst_and_zero_quantity(basis):
    assert line_cost(4, 999, 0, basis).cash_paise == 3996 and line_cost(4, 999, 0, basis).gst_paise == 0
    assert line_cost(0, 999, 1800, basis).cash_paise == 0


def test_invalid_inputs():
    for args in ((1, 100, 10001, EXCL), (-1, 100, 0, EXCL), (1, -5, 0, EXCL), (1, 100, 0, "GROSS")):
        with pytest.raises(ValueError):
            line_cost(*args)


def test_unit_budget():
    assert unit_budget_paise(850, 1800, EXCL, True) == 1003 and unit_budget_paise(850, 1800, EXCL, False) == 850
    assert unit_budget_paise(1003, 1800, INCL, True) == 1003 and unit_budget_paise(1003, 1800, INCL, False) == 850


def test_sql_view_matches_python_costing(conn, seed):
    """The database view v_recommendation_line must compute exactly what costing.py computes."""
    rng = random.Random(7)
    fr = conn.execute("INSERT INTO forecast_run (as_of_month, history_months) VALUES ('2026-10', 12)").lastrowid
    for include in (1, 0):
        run = conn.execute("INSERT INTO recommendation_run (forecast_run_id, budget_paise, storage_free_litres, "
                           "review_period_months, include_gst) VALUES (?, 0, 0, 1, ?)", (fr, include)).lastrowid
        for k in range(60):
            vid = conn.execute("INSERT INTO variant (product_id, sku, label, storage_litres_per_unit) VALUES (?, ?, ?, 0.1)",
                               (seed["product"], f"V{include}-{k}", f"v{include}-{k}")).lastrowid
            packs, pack, price = rng.randint(0, 40), rng.randint(1, 50), rng.randint(0, 99999)
            gst, basis = rng.choice([0, 500, 1200, 1800, 2800, 1234]), rng.choice([EXCL, INCL])
            conn.execute("INSERT INTO recommendation_line (run_id, variant_id, supplier_offer_id, urgency, target_qty, "
                         "recommended_packs, pack_size_snapshot, unit_cost_paise_snapshot, gst_rate_bp_snapshot, "
                         "price_basis_snapshot, reason_code, explanation) VALUES (?, ?, ?, 'NORMAL', 0, ?, ?, ?, ?, ?, 'X', 'x')",
                         (run, vid, seed["offer"], packs, pack, price, gst, basis))
            row = conn.execute("SELECT * FROM v_recommendation_line WHERE run_id = ? AND variant_id = ?", (run, vid)).fetchone()
            c = line_cost(packs * pack, price, gst, basis)
            assert (row["original_excl_paise"], row["original_gst_paise"], row["original_cash_paise"]) == \
                   (c.excl_paise, c.gst_paise, c.cash_paise)
            assert row["original_budget_paise"] == c.budget_amount(bool(include))
