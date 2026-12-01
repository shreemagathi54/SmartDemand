"""Purchase-plan optimiser: costs, targets and urgency, the greedy allocator, an independent validator and an
exhaustive search for comparison.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import asdict, dataclass, field
from typing import Any

from common.core import format_inr


# ================================================================== optimization
# Purchase recommendation (Phase 6): targets, priority allocation of whole packs under budget and
# storage limits, and an independent constraint validator. Pure functions: no Streamlit, no SQLite.
#
# The allocator is a transparent priority heuristic, NOT a guaranteed optimum (see the allocator section
# below). Change ALGORITHM_VERSION whenever a change could alter a recommendation.

ALGORITHM_VERSION = "1.1.0"   # 1.1.0: three passes (protect, cover, buffer)


# ================================================================== costing
# Line costs in integer paise with an explicit GST price basis.
#
# Price basis of a unit price:
#   EXCL — the price does not include GST (GST is added on top);
#   INCL — the price already includes GST (GST is the part inside it).
# GST is computed once per LINE (quantity × price), rounded half-up to the nearest paisa:
#   EXCL: excl = q·p;            gst = round(excl · r / 10000);          cash = excl + gst
#   INCL: cash = q·p;            gst = round(cash · r / (10000 + r));    excl = cash − gst
# (r = GST rate in basis points, 18 % = 1800.) The amount checked against the budget is the cash
# amount when GST is included in the plan, otherwise the amount excluding GST.

EXCL, INCL = "EXCL", "INCL"


def round_half_up_div(numerator: int, denominator: int) -> int:
    """Integer division rounded half up (both arguments non-negative)."""
    if numerator < 0 or denominator <= 0:
        raise ValueError("round_half_up_div expects numerator >= 0 and denominator > 0")
    return (2 * numerator + denominator) // (2 * denominator)


@dataclass(frozen=True)
class LineCost:
    excl_paise: int
    gst_paise: int
    cash_paise: int            # what leaves the shop (excl + gst)

    def budget_amount(self, include_gst: bool) -> int:
        return self.cash_paise if include_gst else self.excl_paise


def line_cost(quantity: int, unit_price_paise: int, gst_bp: int, basis: str) -> LineCost:
    if quantity < 0 or unit_price_paise < 0 or not 0 <= gst_bp <= 10000:
        raise ValueError("quantity, price and GST rate must be non-negative (GST at most 100 %)")
    amount = quantity * unit_price_paise
    if basis == EXCL:
        gst = round_half_up_div(amount * gst_bp, 10000)
        return LineCost(amount, gst, amount + gst)
    if basis == INCL:
        gst = round_half_up_div(amount * gst_bp, 10000 + gst_bp)
        return LineCost(amount - gst, gst, amount)
    raise ValueError("basis must be EXCL or INCL")


def unit_budget_paise(unit_price_paise: int, gst_bp: int, basis: str, include_gst: bool) -> int:
    """Budget amount for ONE unit (used only for ranking/explanations; totals use line_cost)."""
    return line_cost(1, unit_price_paise, gst_bp, basis).budget_amount(include_gst)


# ================================================================== report model
# Plain data structures for purchase planning (no database, no Streamlit).

# reason codes (why a line got what it got) — shown with plain-language explanations
FULL_TARGET = "FULL_TARGET"                 # need met in full
NO_NEED = "NO_NEED"                         # stock + on order already covers the target
PARTIAL_BUDGET = "PARTIAL_BUDGET"           # some packs bought, budget ran out
PARTIAL_STORAGE = "PARTIAL_STORAGE"         # some packs bought, storage ran out
NONE_BUDGET = "NONE_BUDGET"                 # nothing affordable
NONE_STORAGE = "NONE_STORAGE"               # nothing fits
MIN_ORDER_BLOCKED = "MIN_ORDER_BLOCKED"     # the supplier's minimum order does not fit
NO_SUPPLIER = "NO_SUPPLIER"                 # no available offer from an active supplier
ITEM_PAUSED = "ITEM_PAUSED"                 # shop marked the item Temporarily Unavailable
ITEM_DISCONTINUED = "ITEM_DISCONTINUED"
NO_FORECAST = "NO_FORECAST"                 # no forecast (no sales history)

URGENCY_ORDER = {"CRITICAL": 0, "HIGH": 1, "NORMAL": 2, "NONE": 3}
CRITICAL, HIGH, NORMAL, NONE = "CRITICAL", "HIGH", "NORMAL", "NONE"


@dataclass(frozen=True)
class Offer:
    offer_id: int
    supplier_name: str
    unit_price_paise: int
    gst_bp: int
    price_basis: str = EXCL
    pack_size: int = 1
    min_order_packs: int = 1
    lead_time_days: int = 0
    usable: bool = True                     # offer available AND supplier active
    cost_source: str = "ESTIMATE_PRICE_LIST"


@dataclass(frozen=True)
class PlanItem:
    variant_id: int
    sku: str
    status: str                              # ACTIVE / PAUSED / DISCONTINUED
    forecast: tuple[float, ...]              # monthly forecast, current month first ([] = no forecast)
    stock: int
    on_order: int
    safety_stock: int
    storage_litres_per_unit: float
    offer: Offer | None


@dataclass(frozen=True)
class PlanSettings:
    budget_paise: int
    storage_capacity_litres: float
    review_period_months: float = 1.0
    include_gst: bool = True
    cost_basis: str = "ESTIMATED"            # ESTIMATED or LAST_ACTUAL

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Line:
    item: PlanItem
    urgency: str = NONE
    priority: int = 0
    cover_months: float = 0.0
    lead_months: float = 0.0
    demand_cover: float = 0.0                # forecast demand over lead time + review period
    demand_lead: float = 0.0                 # forecast demand over the lead time only
    target_qty: int = 0                      # ceil(demand_cover + safety stock)
    protect_qty: int = 0                     # units needed to stay above safety stock until delivery
    need_qty: int = 0                        # target − available (>= 0)
    cover_qty: int = 0                       # units so demand over the cover period is met (no safety buffer)
    packs_wanted: int = 0
    packs: int = 0
    qty: int = 0
    excl_paise: int = 0
    gst_paise: int = 0
    cash_paise: int = 0
    budget_paise: int = 0
    litres: float = 0.0
    reason_code: str = NO_NEED
    explanation: str = ""
    steps: list[str] = field(default_factory=list)

    @property
    def available(self) -> int:
        return self.item.stock + self.item.on_order

    @property
    def unmet_qty(self) -> int:
        return max(0, self.need_qty - self.qty)


@dataclass
class Plan:
    settings: PlanSettings
    lines: list[Line]
    storage_used_before: float
    storage_free: float
    notes: list[str] = field(default_factory=list)

    @property
    def total_budget_paise(self) -> int:
        return sum(ln.budget_paise for ln in self.lines)

    @property
    def total_cash_paise(self) -> int:
        return sum(ln.cash_paise for ln in self.lines)

    @property
    def total_litres(self) -> float:
        return sum(ln.litres for ln in self.lines)

    @property
    def unmet(self) -> list[Line]:
        return [ln for ln in self.lines if ln.unmet_qty > 0]


# ================================================================== targets
# Target stock, purchase need and urgency for one item (documented assumptions).
#
#   lead (months)   = supplier lead time in days / 30.4375 (average days per month)
#   cover (months)  = lead + review period            stock must last until the NEXT order arrives
#   demand_over(m)  = Σ forecast_k · min(1, m − k)     k = 0, 1, …  (fractional months; beyond the
#                                                      3 forecast months the last month is repeated)
#   target          = ceil(demand_over(cover) + safety stock)
#   available       = stock + quantity already on order
#   need            = max(0, target − available)
#   protect         = max(0, ceil(demand_over(lead) + safety − available))   units needed to stay at or
#                                                      above safety stock until a new order can arrive
#   cover           = max(protect, ceil(demand_over(cover) − available))     units needed not to sell out
#                                                      before the next order arrives (≤ need)
#   packs wanted    = ceil(need / pack size), at least the supplier's minimum order when need > 0
#
# Urgency:
#   CRITICAL  available <= safety stock now, or protect > 0 (will fall below safety before delivery)
#   HIGH      need > 0 and available < demand over the cover period (could sell out before the next order)
#   NORMAL    need > 0 (only the safety buffer at the end of the cover period is short)
#   NONE      no need
# Priority within the plan: urgency, then larger share of the target missing, then higher monthly
# demand, then SKU (deterministic).

DAYS_PER_MONTH = 365.25 / 12


def demand_over(forecast: tuple[float, ...], months: float) -> float:
    if not forecast or months <= 0:
        return 0.0
    total, k = 0.0, 0
    while k < months:
        f = forecast[k] if k < len(forecast) else forecast[-1]
        total += f * min(1.0, months - k)
        k += 1
    return total


def assess(item: PlanItem, s: PlanSettings) -> Line:
    ln = Line(item)
    lead_days = item.offer.lead_time_days if item.offer else 0
    ln.lead_months = lead_days / DAYS_PER_MONTH
    ln.cover_months = ln.lead_months + s.review_period_months
    ln.demand_cover = demand_over(item.forecast, ln.cover_months)
    ln.demand_lead = demand_over(item.forecast, ln.lead_months)
    ln.target_qty = math.ceil(ln.demand_cover + item.safety_stock - 1e-9)
    ln.need_qty = max(0, ln.target_qty - ln.available)
    ln.protect_qty = max(0, math.ceil(ln.demand_lead + item.safety_stock - ln.available - 1e-9))
    ln.cover_qty = min(ln.need_qty, max(ln.protect_qty, math.ceil(ln.demand_cover - ln.available - 1e-9)))

    if item.status == "DISCONTINUED":
        ln.need_qty = ln.protect_qty = 0
        ln.cover_qty = 0
        ln.reason_code, ln.urgency = ITEM_DISCONTINUED, NONE
        ln.steps.append("Discontinued item: never recommended.")
        return ln

    if ln.need_qty == 0:
        ln.urgency = NONE
    elif ln.available <= item.safety_stock or ln.protect_qty > 0:
        ln.urgency = CRITICAL
    elif ln.available < ln.demand_cover:
        ln.urgency = HIGH
    else:
        ln.urgency = NORMAL

    ln.steps.append(
        f"Cover period {ln.cover_months:.2f} months = lead time {lead_days} days ({ln.lead_months:.2f} months) "
        f"+ review period {s.review_period_months:g} month(s).")
    if item.forecast:
        ln.steps.append(f"Forecast demand over the cover period = {ln.demand_cover:.2f} units "
                        f"(monthly forecast {', '.join(f'{f:.1f}' for f in item.forecast)}).")
    else:
        ln.steps.append("No forecast (no sales history): target is the safety stock only.")
    ln.steps.append(f"Target = ceil({ln.demand_cover:.2f} + safety stock {item.safety_stock}) = {ln.target_qty}. "
                    f"Available = stock {item.stock} + on order {item.on_order} = {ln.available}. "
                    f"Need = {ln.need_qty}.")
    if ln.protect_qty:
        ln.steps.append(f"Protection: demand during lead time {ln.demand_lead:.2f} + safety {item.safety_stock} "
                        f"− available {ln.available} → {ln.protect_qty} unit(s) needed to avoid dropping below "
                        "safety stock before delivery.")

    if ln.need_qty == 0:
        ln.reason_code = NO_FORECAST if not item.forecast else NO_NEED
        return ln
    if item.status == "PAUSED":
        ln.reason_code = ITEM_PAUSED
        ln.steps.append("Item is Temporarily Unavailable (paused by the shop): nothing recommended.")
        return ln
    if item.offer is None or not item.offer.usable:
        ln.reason_code = NO_SUPPLIER
        ln.steps.append("No available offer from an active supplier: cannot buy.")
        return ln
    pack, min_packs = item.offer.pack_size, item.offer.min_order_packs
    ln.packs_wanted = max(min_packs, math.ceil(ln.need_qty / pack))
    extra = ln.packs_wanted * pack - ln.need_qty
    ln.steps.append(f"Packs wanted = max(minimum {min_packs}, ceil({ln.need_qty} / {pack})) = {ln.packs_wanted} "
                    f"({ln.packs_wanted * pack} units" + (f", {extra} more than needed because of pack size/minimum)"
                                                          if extra else ")") + ".")
    return ln


def priority_key(ln: Line) -> tuple:
    share_missing = ln.need_qty / ln.target_qty if ln.target_qty else 0.0
    monthly = sum(ln.item.forecast) / len(ln.item.forecast) if ln.item.forecast else 0.0
    return (URGENCY_ORDER[ln.urgency], -share_missing, -monthly, ln.item.sku)


# ================================================================== allocator
# Priority allocation of whole packs under a budget and a storage limit.
#
# Algorithm (transparent, NOT guaranteed optimal):
#   0. assess every item (targets.py) and sort by priority;
#   1. PROTECT pass — in priority order, buy the packs needed to stay above safety stock until delivery;
#   2. COVER pass   — in priority order, add packs so forecast demand over the cover period is met
#                     (no sell-out before the next order arrives);
#   3. BUFFER pass  — in priority order, add packs up to the full target (demand + safety stock).
#   The middle pass was added after comparison with exhaustive search showed the two-pass version
#   funding one item's safety buffer before another item's sell-out prevention.
#   Each step takes the largest number of whole packs that fits BOTH the remaining budget and the
#   remaining storage, and never fewer than the supplier's minimum order (0 or >= minimum).
# Why not an exact solver: choosing integer packs under two limits is a 2-constraint integer knapsack
# (NP-hard in general). An exact method would need a solver library and could not be explained line by
# line. This greedy rule can be wrong in edge cases (e.g. one expensive urgent item using the budget that
# could have covered two smaller ones); tests compare it with exhaustive search on small cases and
# `validator.py` independently re-checks every constraint.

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


# ================================================================== validator
# Independent constraint check for any set of pack quantities.
#
# Deliberately does NOT reuse the allocator: it recomputes totals from the raw item data, so a bug in
# the allocator (or an owner override) cannot slip through unnoticed. Uses the single shared cost
# formula in costing.py.

EPS = 1e-9


@dataclass(frozen=True)
class Violation:
    code: str                  # BUDGET, STORAGE, MIN_ORDER, NO_SUPPLIER, NOT_ACTIVE, NEGATIVE
    variant_id: int | None
    message: str


def validate(items: list[PlanItem], packs: dict[int, int], settings: PlanSettings,
             storage_used_before: float) -> list[Violation]:
    by_id = {i.variant_id: i for i in items}
    out: list[Violation] = []
    total_budget, total_litres = 0, 0.0
    for vid, p in packs.items():
        item = by_id.get(vid)
        if item is None:
            out.append(Violation("UNKNOWN_ITEM", vid, f"item {vid} is not part of this plan"))
            continue
        if not isinstance(p, int) or p < 0:
            out.append(Violation("NEGATIVE", vid, f"{item.sku}: packs must be a whole number ≥ 0"))
            continue
        if p == 0:
            continue
        if item.status != "ACTIVE":
            out.append(Violation("NOT_ACTIVE", vid, f"{item.sku} is {item.status.lower()} and must not be bought"))
        if item.offer is None or not item.offer.usable:
            out.append(Violation("NO_SUPPLIER", vid, f"{item.sku} has no available supplier offer"))
            continue
        if p < item.offer.min_order_packs:
            out.append(Violation("MIN_ORDER", vid, f"{item.sku}: {p} pack(s) is below the supplier minimum of "
                                                  f"{item.offer.min_order_packs}"))
        qty = p * item.offer.pack_size                    # quantity is a whole number of packs by construction
        total_budget += line_cost(qty, item.offer.unit_price_paise, item.offer.gst_bp,
                                  item.offer.price_basis).budget_amount(settings.include_gst)
        total_litres += qty * item.storage_litres_per_unit
    if total_budget > settings.budget_paise:
        out.append(Violation("BUDGET", None, f"total {format_inr(total_budget)} exceeds the budget "
                                             f"{format_inr(settings.budget_paise)} by "
                                             f"{format_inr(total_budget - settings.budget_paise)}"))
    free = max(0.0, settings.storage_capacity_litres - storage_used_before)
    if total_litres > free + EPS:
        out.append(Violation("STORAGE", None, f"needs {total_litres:.2f} L but only {free:.2f} L is free "
                                              f"(over by {total_litres - free:.2f} L)"))
    return out


# ================================================================== exhaustive
# Exhaustive search for SMALL plans — used only to measure how good the greedy allocator is.
#
# Objective (lexicographic, smaller is better), matching the planner's stated priorities:
#   1. units of PROTECTION need left unmet on CRITICAL items (risk of falling below safety stock),
#   2. units of need left unmet on CRITICAL and HIGH items,
#   3. units of need left unmet on all items,
#   4. money spent (cheaper wins a tie).
# Candidate packs per item: 0, or min_order … packs_wanted (the allocator never buys beyond the need).
# Exponential in the number of items, so only for ≤ ~6 items with few packs each.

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
