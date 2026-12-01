"""Targets, urgency, allocation under budget/storage, pack rules, impossible cases, validator."""

import random

import pytest

from smartshop.optimization import model as M
from smartshop.optimization.allocator import build_plan
from smartshop.optimization.costing import line_cost
from smartshop.optimization.targets import DAYS_PER_MONTH, assess, demand_over
from smartshop.optimization.validator import validate
from tests.unit.optimization.helpers import item, settings


def plan(items, s=None, used=0.0):
    p = build_plan(items, s or settings(), used)
    return p, {ln.item.variant_id: ln for ln in p.lines}


def check_valid(items, p, s, used=0.0):
    assert validate(items, {ln.item.variant_id: ln.packs for ln in p.lines}, s, used) == []


# ---------------------------------------------------------------- targets
def test_demand_over_fractional_months():
    assert demand_over((10, 20, 30), 1) == 10
    assert demand_over((10, 20, 30), 1.5) == 20                       # 10 + 0.5 × 20
    assert demand_over((10, 20, 30), 4) == 90                         # 10+20+30 + last month repeated
    assert demand_over((), 2) == 0 and demand_over((5,), 0) == 0


def test_target_need_and_protect_by_hand():
    # lead 15 days ≈ 0.49 months; cover ≈ 1.49 months; forecast 60/month; safety 10; stock 25
    i = item(forecast=(60, 60, 60), stock=25, safety=10, lead=15, pack=12)
    ln = assess(i, settings())
    lead_m = 15 / DAYS_PER_MONTH
    assert ln.demand_cover == pytest.approx(60 * (1 + lead_m))
    assert ln.target_qty == 100                                         # ceil(89.57 + 10)
    assert ln.need_qty == 75 and ln.packs_wanted == 7                  # ceil(75 / 12)
    assert ln.protect_qty == 15                                          # ceil(29.57 + 10 − 25)
    assert ln.urgency == M.CRITICAL


@pytest.mark.parametrize("stock, on_order, expected", [
    (5, 0, M.CRITICAL),      # at/below safety stock (safety 5)
    (19, 0, M.CRITICAL),     # lead demand 14.78 + safety 5 = 19.78 > 19 → falls below safety before delivery
    (20, 0, M.HIGH),         # 19.78 <= 20: lasts until delivery, but not the whole cover period
    (30, 0, M.HIGH),         # survives lead time but cannot cover the cover period (45)
    (44, 0, M.HIGH),
    (46, 0, M.NORMAL),       # covers demand 45 but not demand + safety (50)
    (40, 10, M.NONE),        # on-order counts: 50 available = target 50
])
def test_urgency_categories(stock, on_order, expected):
    i = item(forecast=(30, 30, 30), stock=stock, on_order=on_order, safety=5, lead=int(DAYS_PER_MONTH / 2 + 0.5))
    ln = assess(i, settings(review=1))
    assert ln.urgency == expected, (ln.demand_lead, ln.demand_cover, ln.target_qty)


def test_insufficient_stock_zero_is_critical():
    assert assess(item(stock=0, safety=0, lead=3), settings()).urgency == M.CRITICAL


def test_no_forecast_targets_safety_stock_only():
    ln = assess(item(forecast=(), stock=2, safety=10), settings())
    assert ln.target_qty == 10 and ln.need_qty == 8 and "safety stock only" in " ".join(ln.steps)
    assert assess(item(forecast=(), stock=10, safety=10), settings()).reason_code == M.NO_FORECAST


# ---------------------------------------------------------------- unavailable / discontinued / paused
@pytest.mark.parametrize("kwargs, code", [
    (dict(status="DISCONTINUED"), M.ITEM_DISCONTINUED), (dict(status="PAUSED"), M.ITEM_PAUSED),
    (dict(usable=False), M.NO_SUPPLIER), (dict(offer=False), M.NO_SUPPLIER),
])
def test_items_that_cannot_be_bought(kwargs, code):
    p, by = plan([item(stock=0, **kwargs)])
    assert by[1].packs == 0 and by[1].reason_code == code and by[1].explanation
    if code != M.ITEM_DISCONTINUED:
        assert by[1].need_qty > 0 and by[1].unmet_qty == by[1].need_qty        # reported as unmet


# ---------------------------------------------------------------- pack sizes and minimum orders
def test_whole_packs_and_minimum_order():
    p, by = plan([item(forecast=(7, 7, 7), pack=10, min_packs=3)])
    ln = by[1]
    assert ln.need_qty == 7 and ln.packs == 3 and ln.qty == 30 and ln.qty % 10 == 0
    assert "23 more than needed" in ln.explanation


def test_minimum_order_blocked_when_smaller_quantity_would_fit():
    s = settings(budget=2500)                                   # one pack (₹10) fits, the minimum (3 packs) does not
    p, by = plan([item(forecast=(7, 7, 7), pack=1, min_packs=30, price=100)], s)
    assert by[1].packs == 0 and by[1].reason_code == M.MIN_ORDER_BLOCKED
    check_valid([item(forecast=(7, 7, 7), pack=1, min_packs=30, price=100)], p, s)


# ---------------------------------------------------------------- budget and storage
def test_budget_respected_and_partial_fill_explained():
    items = [item(1, forecast=(100, 100, 100), price=1000, pack=10)]        # needs 10 packs × ₹100
    s = settings(budget=45_000)                                              # ₹450 → 4 packs
    p, by = plan(items, s)
    assert by[1].packs == 4 and by[1].reason_code == M.PARTIAL_BUDGET
    assert p.total_budget_paise <= s.budget_paise and by[1].unmet_qty == 60
    assert "limited by budget" in by[1].explanation
    check_valid(items, p, s)


def test_gst_counts_against_budget():
    items = [item(1, forecast=(10, 10, 10), price=1000, gst=1800, pack=1)]  # each unit ₹11.80 incl. GST
    s_incl, s_excl = settings(budget=10_000), settings(budget=10_000, include_gst=False)
    assert plan(items, s_incl)[1][1].packs == 8                              # 8 × 11.80 = 94.40
    assert plan(items, s_excl)[1][1].packs == 10                             # 10 × 10.00 = 100.00
    for s in (s_incl, s_excl):
        check_valid(items, plan(items, s)[0], s)


def test_storage_respected():
    items = [item(1, forecast=(100, 100, 100), pack=10, litres=0.5)]        # 5 L per pack
    s = settings(capacity=60)
    p, by = plan(items, s, used=38)                                          # 22 L free → 4 packs
    assert by[1].packs == 4 and by[1].reason_code == M.PARTIAL_STORAGE
    assert p.total_litres <= p.storage_free
    check_valid(items, p, s, used=38)


def test_zero_budget():
    items = [item(1, stock=0, safety=5), item(2, stock=0)]
    p, by = plan(items, settings(budget=0))
    assert all(ln.packs == 0 and ln.reason_code == M.NONE_BUDGET for ln in by.values())
    assert len(p.unmet) == 2


def test_zero_capacity_and_already_full_store():
    items = [item(1)]
    p, by = plan(items, settings(capacity=0))
    assert by[1].packs == 0 and by[1].reason_code == M.NONE_STORAGE
    p2, by2 = plan(items, settings(capacity=50), used=80)
    assert p2.storage_free == 0 and by2[1].reason_code == M.NONE_STORAGE and "no storage is free" in p2.notes[0]


def test_impossible_constraints_report_every_unmet_item():
    items = [item(k, forecast=(20, 20, 20), stock=0, safety=5, price=500, pack=5) for k in range(1, 6)]
    s = settings(budget=1)
    p, _ = plan(items, s)
    assert p.total_budget_paise == 0 and len(p.unmet) == 5
    assert all(ln.explanation and ln.reason_code == M.NONE_BUDGET and ln.unmet_qty > 0 for ln in p.lines)
    check_valid(items, p, s)


# ---------------------------------------------------------------- priorities and safety stock
def test_protect_pass_serves_urgent_items_before_top_ups():
    urgent = item(1, sku="URGENT", forecast=(10, 10, 10), stock=1, safety=10, price=1000, lead=15)
    comfy = item(2, sku="COMFY", forecast=(100, 100, 100), stock=80, safety=0, price=1000)
    s = settings(budget=25_000)                                            # 25 units only
    p, by = plan([comfy, urgent], s)
    assert [ln.item.sku for ln in p.lines][:2] == ["URGENT", "COMFY"]
    assert by[1].qty >= by[1].protect_qty                                 # protected first
    assert by[1].qty + by[2].qty == 25
    check_valid([comfy, urgent], p, s)


def test_safety_stock_raises_target():
    without = assess(item(forecast=(30, 30, 30), stock=30, safety=0), settings())
    with_ss = assess(item(forecast=(30, 30, 30), stock=30, safety=12), settings())
    assert without.need_qty == 0 and with_ss.need_qty == 12


def test_deterministic_ordering():
    items = [item(k, sku=f"S{k}", forecast=(10, 10, 10)) for k in (3, 1, 2)]
    a, b = plan(items)[0], plan(list(reversed(items)))[0]
    assert [ln.item.sku for ln in a.lines] == [ln.item.sku for ln in b.lines] == ["S1", "S2", "S3"]


def test_enough_resources_meet_every_target():
    items = [item(k, forecast=(k * 10,) * 3, stock=k, safety=k, pack=k + 1) for k in range(1, 6)]
    p, _ = plan(items)
    assert p.unmet == [] and all(ln.reason_code in (M.FULL_TARGET, M.NO_NEED) for ln in p.lines)


# ---------------------------------------------------------------- validator catches every violation type
def test_validator_detects_each_violation():
    items = [item(1, price=1000, pack=10, min_packs=2, litres=1.0), item(2, usable=False), item(3, status="PAUSED"),
             item(4, status="DISCONTINUED")]
    s = settings(budget=10_000, capacity=15)
    codes = {x.code for x in validate(items, {1: 1, 2: 1, 3: 1, 4: 1, 99: 1}, s, 0)}
    assert codes >= {"MIN_ORDER", "NO_SUPPLIER", "NOT_ACTIVE", "UNKNOWN_ITEM"}
    codes = {x.code for x in validate(items, {1: 3}, s, 0)}                 # 30 units ₹300 / 30 L
    assert codes == {"BUDGET", "STORAGE"}
    assert {x.code for x in validate(items, {1: -1}, s, 0)} == {"NEGATIVE"}
    assert validate(items, {1: 0}, s, 0) == []


# ---------------------------------------------------------------- property test: never violates
def random_items(rng, n):
    return [item(k, sku=f"R{k:02d}", forecast=tuple(rng.uniform(0, 80) for _ in range(3)), stock=rng.randint(0, 60),
                 on_order=rng.choice([0, 0, 10]), safety=rng.randint(0, 20), price=rng.randint(50, 5000),
                 gst=rng.choice([0, 500, 1200, 1800]), basis=rng.choice(["EXCL", "INCL"]),
                 pack=rng.choice([1, 5, 10, 12, 20]), min_packs=rng.choice([1, 1, 2, 3]), lead=rng.randint(0, 30),
                 litres=rng.choice([0.01, 0.05, 0.4, 1.5]), usable=rng.random() > 0.1,
                 status=rng.choice(["ACTIVE"] * 8 + ["PAUSED", "DISCONTINUED"])) for k in range(n)]


def test_200_random_plans_never_violate_constraints():
    rng = random.Random(2026)
    for _ in range(200):
        items = random_items(rng, rng.randint(1, 15))
        s = settings(budget=rng.choice([0, 1000, 50_000, 500_000, 5_000_000]), capacity=rng.choice([0, 5, 40, 500]),
                     review=rng.randint(1, 3), include_gst=rng.random() > 0.3)
        used = rng.choice([0.0, 10.0, 600.0])
        p = build_plan(items, s, used)
        check_valid(items, p, s, used)
        for ln in p.lines:
            assert ln.explanation and (ln.packs == 0 or ln.qty == ln.packs * ln.item.offer.pack_size)
            if ln.packs:
                assert ln.cash_paise == line_cost(ln.qty, ln.item.offer.unit_price_paise, ln.item.offer.gst_bp,
                                                  ln.item.offer.price_basis).cash_paise
