"""Exhaustive search for SMALL plans — used only to measure how good the greedy allocator is.

Objective (lexicographic, smaller is better), matching the planner's stated priorities:
  1. units of PROTECTION need left unmet on CRITICAL items (risk of falling below safety stock),
  2. units of need left unmet on CRITICAL and HIGH items,
  3. units of need left unmet on all items,
  4. money spent (cheaper wins a tie).
Candidate packs per item: 0, or min_order … packs_wanted (the allocator never buys beyond the need).
Exponential in the number of items, so only for ≤ ~6 items with few packs each.
"""

from __future__ import annotations

import itertools

from smartshop.optimization.allocator import build_plan
from smartshop.optimization.costing import line_cost
from smartshop.optimization.model import CRITICAL, HIGH, Line, PlanItem, PlanSettings
from smartshop.optimization.targets import assess

EPS = 1e-9


def score(lines: list[Line], packs: dict[int, int], include_gst: bool) -> tuple[int, int, int, int]:
    crit_protect = urgent = total = spent = 0
    for ln in lines:
        p = packs.get(ln.item.variant_id, 0)
        qty = p * ln.item.offer.pack_size if (p and ln.item.offer) else 0
        unmet = max(0, ln.need_qty - qty)
        total += unmet
        if ln.urgency in (CRITICAL, HIGH):
            urgent += unmet
        if ln.urgency == CRITICAL:
            crit_protect += max(0, ln.protect_qty - qty)
        if qty:
            o = ln.item.offer
            spent += line_cost(qty, o.unit_price_paise, o.gst_bp, o.price_basis).budget_amount(include_gst)
    return crit_protect, urgent, total, spent


def best_plan(items: list[PlanItem], s: PlanSettings, used: float) -> tuple[tuple, dict[int, int]]:
    lines = [assess(i, s) for i in items]
    free = max(0.0, s.storage_capacity_litres - used)
    choices = []
    for ln in lines:
        if ln.packs_wanted == 0:
            choices.append([0])
        else:
            choices.append([0] + list(range(ln.item.offer.min_order_packs, ln.packs_wanted + 1)))
    best = None
    for combo in itertools.product(*choices):
        money = litres = 0
        for ln, p in zip(lines, combo):
            if p:
                o = ln.item.offer
                money += line_cost(p * o.pack_size, o.unit_price_paise, o.gst_bp, o.price_basis).budget_amount(s.include_gst)
                litres += p * o.pack_size * ln.item.storage_litres_per_unit
        if money > s.budget_paise or litres > free + EPS:
            continue
        packs = {ln.item.variant_id: p for ln, p in zip(lines, combo)}
        sc = score(lines, packs, s.include_gst)
        if best is None or sc < best[0]:
            best = (sc, packs)
    return best


def compare(items: list[PlanItem], s: PlanSettings, used: float) -> tuple[tuple, tuple]:
    """(greedy score, exhaustive best score)."""
    plan = build_plan(items, s, used)
    greedy = score(plan.lines, {ln.item.variant_id: ln.packs for ln in plan.lines}, s.include_gst)
    return greedy, best_plan(items, s, used)[0]
