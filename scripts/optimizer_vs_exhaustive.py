"""Measure the greedy allocator against exhaustive search on random SMALL synthetic plans.

Usage: python scripts/optimizer_vs_exhaustive.py [cases] [seed]
Prints how often greedy reaches the best possible score and the size of its misses.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from smartshop.optimization.costing import EXCL, INCL  # noqa: E402
from smartshop.optimization.exhaustive import compare  # noqa: E402
from smartshop.optimization.model import Offer, PlanItem, PlanSettings  # noqa: E402


def random_case(rng: random.Random):
    items = []
    for k in range(rng.randint(2, 5)):
        pack = rng.choice([5, 10, 12])
        items.append(PlanItem(k, f"S{k}", "ACTIVE", tuple(rng.uniform(5, 40) for _ in range(3)), rng.randint(0, 30), 0,
                              rng.randint(0, 15), rng.choice([0.05, 0.4, 1.0]),
                              Offer(k, "Synthetic", rng.randint(100, 3000), rng.choice([0, 1200, 1800]),
                                    rng.choice([EXCL, INCL]), pack, rng.choice([1, 1, 2]), rng.randint(0, 20))))
    s = PlanSettings(rng.randint(5_000, 150_000), rng.choice([5.0, 15.0, 60.0, 1000.0]), 1, rng.random() > 0.3)
    return items, s


def run(cases: int = 500, seed: int = 2026) -> dict:
    rng = random.Random(seed)
    stats = {"cases": cases, "equal": 0, "worse_tier1": 0, "worse_tier2": 0, "worse_tier3": 0, "worse_cost_only": 0,
             "max_extra_unmet_units": 0, "max_extra_urgent_units": 0}
    for _ in range(cases):
        items, s = random_case(rng)
        g, b = compare(items, s, 0.0)
        if g == b:
            stats["equal"] += 1
            continue
        tier = next(i for i in range(4) if g[i] != b[i])
        stats[["worse_tier1", "worse_tier2", "worse_tier3", "worse_cost_only"][tier]] += 1
        stats["max_extra_unmet_units"] = max(stats["max_extra_unmet_units"], g[2] - b[2])
        stats["max_extra_urgent_units"] = max(stats["max_extra_urgent_units"], g[1] - b[1])
    return stats


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    sd = int(sys.argv[2]) if len(sys.argv) > 2 else 2026
    r = run(n, sd)
    print(f"{r['cases']} random small plans (2–5 items), seed {sd}:")
    print(f"  greedy equals exhaustive best:            {r['equal']} ({r['equal'] / r['cases']:.1%})")
    print(f"  worse on protection of CRITICAL items:    {r['worse_tier1']}")
    print(f"  worse on unmet CRITICAL+HIGH need:        {r['worse_tier2']}")
    print(f"  worse only on total unmet need:           {r['worse_tier3']}")
    print(f"  same needs met, but spends more:          {r['worse_cost_only']}")
    print(f"  largest extra unmet units (all items):    {r['max_extra_unmet_units']}")
    print(f"  largest extra unmet units (urgent items): {r['max_extra_urgent_units']}")
