"""Target stock, purchase need and urgency for one item (documented assumptions, D-045).

  lead (months)   = supplier lead time in days / 30.4375 (average days per month)
  cover (months)  = lead + review period            stock must last until the NEXT order arrives
  demand_over(m)  = Σ forecast_k · min(1, m − k)     k = 0, 1, …  (fractional months; beyond the
                                                     3 forecast months the last month is repeated)
  target          = ceil(demand_over(cover) + safety stock)
  available       = stock + quantity already on order
  need            = max(0, target − available)
  protect         = max(0, ceil(demand_over(lead) + safety − available))   units needed to stay at or
                                                     above safety stock until a new order can arrive
  cover           = max(protect, ceil(demand_over(cover) − available))     units needed not to sell out
                                                     before the next order arrives (≤ need)
  packs wanted    = ceil(need / pack size), at least the supplier's minimum order when need > 0

Urgency:
  CRITICAL  available <= safety stock now, or protect > 0 (will fall below safety before delivery)
  HIGH      need > 0 and available < demand over the cover period (could sell out before the next order)
  NORMAL    need > 0 (only the safety buffer at the end of the cover period is short)
  NONE      no need
Priority within the plan: urgency, then larger share of the target missing, then higher monthly
demand, then SKU (deterministic).
"""

from __future__ import annotations

import math

from smartshop.optimization.model import (CRITICAL, HIGH, ITEM_DISCONTINUED, ITEM_PAUSED, NO_FORECAST, NO_NEED,
                                          NO_SUPPLIER, NONE, NORMAL, URGENCY_ORDER, Line, PlanItem, PlanSettings)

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
