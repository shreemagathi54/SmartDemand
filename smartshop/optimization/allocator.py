"""Priority allocation of whole packs under a budget and a storage limit (D-046).

Algorithm (transparent, NOT guaranteed optimal):
  0. assess every item (targets.py) and sort by priority;
  1. PROTECT pass — in priority order, buy the packs needed to stay above safety stock until delivery;
  2. COVER pass   — in priority order, add packs so forecast demand over the cover period is met
                    (no sell-out before the next order arrives);
  3. BUFFER pass  — in priority order, add packs up to the full target (demand + safety stock).
  The middle pass was added after comparison with exhaustive search showed the two-pass version
  funding one item's safety buffer before another item's sell-out prevention (D-046).
  Each step takes the largest number of whole packs that fits BOTH the remaining budget and the
  remaining storage, and never fewer than the supplier's minimum order (0 or >= minimum).
Why not an exact solver: choosing integer packs under two limits is a 2-constraint integer knapsack
(NP-hard in general). An exact method would need a solver library and could not be explained line by
line. This greedy rule can be wrong in edge cases (e.g. one expensive urgent item using the budget that
could have covered two smaller ones); tests compare it with exhaustive search on small cases and
`validator.py` independently re-checks every constraint.
"""

from __future__ import annotations

from smartshop.core.money import format_inr
from smartshop.optimization.costing import line_cost
from smartshop.optimization.model import (FULL_TARGET, MIN_ORDER_BLOCKED, NONE_BUDGET, NONE_STORAGE, PARTIAL_BUDGET,
                                          PARTIAL_STORAGE, Line, Plan, PlanItem, PlanSettings)
from smartshop.optimization.targets import assess, priority_key

EPS = 1e-9


def _cost(item: PlanItem, packs: int, include_gst: bool):
    o = item.offer
    return line_cost(packs * o.pack_size, o.unit_price_paise, o.gst_bp, o.price_basis), packs * o.pack_size * item.storage_litres_per_unit


def _fits(ln: Line, packs: int, budget_left: int, storage_left: float, include_gst: bool) -> tuple[bool, bool]:
    """(budget ok, storage ok) for raising this line from ln.packs to `packs`."""
    cost_new, litres_new = _cost(ln.item, packs, include_gst)
    cost_old, litres_old = _cost(ln.item, ln.packs, include_gst)
    extra_cost = cost_new.budget_amount(include_gst) - cost_old.budget_amount(include_gst)
    extra_litres = litres_new - litres_old
    return extra_cost <= budget_left, extra_litres <= storage_left + EPS


def _raise_to(ln: Line, goal: int, budget_left: int, storage_left: float, include_gst: bool) -> tuple[int, str | None]:
    """Largest packs in (ln.packs, goal] that fit; returns (packs, blocking constraint or None)."""
    min_packs = ln.item.offer.min_order_packs
    best, blocker = ln.packs, None
    for p in range(ln.packs + 1, goal + 1):
        if p < min_packs and ln.packs == 0:
            continue                                   # below the minimum order is not a valid quantity
        b_ok, s_ok = _fits(ln, p, budget_left, storage_left, include_gst)
        if b_ok and s_ok:
            best = p
        else:
            blocker = "budget" if not b_ok else "storage"
            if not b_ok and not s_ok:
                blocker = "budget and storage"
            break
    if best == ln.packs and ln.packs == 0 and goal >= 1 and min_packs > 1 and blocker:
        b1, s1 = _fits(ln, 1, budget_left, storage_left, include_gst)
        if b1 and s1:
            blocker = "minimum order"
    return best, blocker


def build_plan(items: list[PlanItem], settings: PlanSettings, storage_used_before: float) -> Plan:
    if settings.budget_paise < 0 or settings.storage_capacity_litres < 0:
        raise ValueError("budget and storage capacity cannot be negative")
    free = max(0.0, settings.storage_capacity_litres - storage_used_before)
    plan = Plan(settings, [], storage_used_before, free)
    if storage_used_before > settings.storage_capacity_litres + EPS:
        plan.notes.append(f"Stock already uses {storage_used_before:.1f} L, more than the capacity "
                          f"{settings.storage_capacity_litres:.1f} L: no storage is free.")
    lines = sorted((assess(i, settings) for i in items), key=priority_key)
    for rank, ln in enumerate(lines, start=1):
        ln.priority = rank
    plan.lines = lines
    buyable = [ln for ln in lines if ln.packs_wanted > 0]
    budget_left, storage_left = settings.budget_paise, free
    blockers: dict[int, str] = {}

    for phase in ("protect", "cover", "buffer"):
        for ln in buyable:
            pack = ln.item.offer.pack_size
            if phase == "buffer":
                goal = ln.packs_wanted
            else:
                units = ln.protect_qty if phase == "protect" else ln.cover_qty
                if not units:
                    continue
                goal = min(ln.packs_wanted, max(ln.item.offer.min_order_packs, -(-units // pack)))
            if goal <= ln.packs:
                continue
            before_cost, before_l = _cost(ln.item, ln.packs, settings.include_gst)
            new_packs, blocker = _raise_to(ln, goal, budget_left, storage_left, settings.include_gst)
            after_cost, after_l = _cost(ln.item, new_packs, settings.include_gst)
            budget_left -= after_cost.budget_amount(settings.include_gst) - before_cost.budget_amount(settings.include_gst)
            storage_left -= after_l - before_l
            if new_packs > ln.packs:
                ln.steps.append(f"{phase.capitalize()} pass: {ln.packs} → {new_packs} pack(s).")
            ln.packs = new_packs
            if blocker and new_packs < goal:
                blockers[ln.item.variant_id] = blocker
                ln.steps.append(f"{phase.capitalize()} pass stopped by {blocker}: budget left "
                                f"{format_inr(budget_left)}, storage left {storage_left:.2f} L.")

    for ln in lines:
        if ln.packs_wanted == 0:
            ln.explanation = _explain(ln, None)
            continue
        cost, litres = _cost(ln.item, ln.packs, settings.include_gst)
        ln.qty = ln.packs * ln.item.offer.pack_size
        ln.excl_paise, ln.gst_paise, ln.cash_paise = cost.excl_paise, cost.gst_paise, cost.cash_paise
        ln.budget_paise, ln.litres = cost.budget_amount(settings.include_gst), litres
        blocker = blockers.get(ln.item.variant_id)
        if ln.packs >= ln.packs_wanted:
            ln.reason_code = FULL_TARGET
        elif blocker == "minimum order":
            ln.reason_code = MIN_ORDER_BLOCKED
        elif ln.packs > 0:
            ln.reason_code = PARTIAL_STORAGE if blocker == "storage" else PARTIAL_BUDGET
        else:
            ln.reason_code = NONE_STORAGE if blocker == "storage" else NONE_BUDGET
        ln.explanation = _explain(ln, blocker)
    return plan


REASON_TEXT = {
    "FULL_TARGET": "Target can be met in full.",
    "NO_NEED": "No purchase needed: stock plus orders already cover the target.",
    "NO_FORECAST": "No purchase needed: no sales history, and stock already covers the safety stock.",
    "PARTIAL_BUDGET": "Only part of the target fits within the remaining budget.",
    "PARTIAL_STORAGE": "Only part of the target fits within the remaining storage space.",
    "NONE_BUDGET": "Nothing can be bought: the remaining budget does not cover even one valid order.",
    "NONE_STORAGE": "Nothing can be bought: no storage space left for even one valid order.",
    "MIN_ORDER_BLOCKED": "Nothing can be bought: the supplier's minimum order does not fit, although a smaller quantity would.",
    "NO_SUPPLIER": "Cannot buy: no available offer from an active supplier.",
    "ITEM_PAUSED": "Not recommended: the item is Temporarily Unavailable in the shop.",
    "ITEM_DISCONTINUED": "Not recommended: the item is discontinued.",
}


def _explain(ln: Line, blocker: str | None) -> str:
    parts = [f"{ln.urgency}. {REASON_TEXT[ln.reason_code]}"]
    if ln.packs:
        parts.append(f"Buy {ln.packs} pack(s) of {ln.item.offer.pack_size} = {ln.qty} units from "
                     f"{ln.item.offer.supplier_name}, {format_inr(ln.cash_paise)} incl. GST "
                     f"({format_inr(ln.excl_paise)} + GST {format_inr(ln.gst_paise)}; cost source "
                     f"{ln.item.offer.cost_source}), {ln.litres:.2f} L.")
    if ln.unmet_qty:
        parts.append(f"Unmet: {ln.unmet_qty} unit(s) of the need {ln.need_qty}"
                     + (f" — limited by {blocker}." if blocker else "."))
    return " ".join(parts + ln.steps)
