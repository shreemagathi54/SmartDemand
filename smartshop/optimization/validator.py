"""Independent constraint check for any set of pack quantities (D-009, D-046).

Deliberately does NOT reuse the allocator: it recomputes totals from the raw item data, so a bug in
the allocator (or an owner override) cannot slip through unnoticed. Uses the single shared cost
formula in costing.py.
"""

from __future__ import annotations

from dataclasses import dataclass

from smartshop.core.money import format_inr
from smartshop.optimization.costing import line_cost
from smartshop.optimization.model import PlanItem, PlanSettings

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
