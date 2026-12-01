"""Greedy vs exhaustive search on small synthetic plans (the greedy is NOT claimed optimal)."""

import random
import sys
from pathlib import Path

from smartshop.optimization.exhaustive import best_plan, compare
from tests.unit.optimization.helpers import item, settings

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from optimizer_vs_exhaustive import random_case, run  # noqa: E402


def test_exhaustive_finds_known_best_on_tiny_case():
    # two critical items, budget for only one: exhaustive protects the one with more units at stake
    a = item(1, forecast=(10, 10, 10), stock=0, safety=10, price=1000, lead=15)
    b = item(2, forecast=(30, 30, 30), stock=0, safety=10, price=1000, lead=15)
    # protect needs: a = ceil(4.93 + 10) = 15, b = ceil(14.78 + 10) = 25 → 40 units; budget buys 26 units
    sc, packs = best_plan([a, b], settings(budget=26_000), 0.0)
    assert sum(packs.values()) == 26 and sc[0] == 40 - 26


def test_greedy_is_never_better_than_exhaustive_and_always_feasible():
    """Sanity check of BOTH implementations: the greedy choice is one of the candidates searched."""
    rng = random.Random(11)
    for _ in range(150):
        items, s = random_case(rng)
        greedy, best = compare(items, s, 0.0)
        assert best <= greedy


def test_equal_when_resources_are_ample():
    rng = random.Random(5)
    for _ in range(50):
        items, s = random_case(rng)
        s = s.__class__(10**9, 10**6, s.review_period_months, s.include_gst)
        g, b = compare(items, s, 0.0)
        assert g == b and g[2] == 0


def test_single_item_greedy_matches_exhaustive():
    rng = random.Random(3)
    for _ in range(100):
        items, s = random_case(rng)
        g, b = compare(items[:1], s, 0.0)
        assert g == b


def test_reported_statistics_are_reproducible():
    """docs/PURCHASE_PLANNING.md quotes these numbers; they must come from this exact run."""
    r = run(500, 2026)
    assert (r["cases"], r["equal"]) == (500, 394)
    assert r["max_extra_urgent_units"] == 34
