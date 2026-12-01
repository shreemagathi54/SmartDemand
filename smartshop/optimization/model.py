"""Plain data structures for purchase planning (no database, no Streamlit)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from smartshop.optimization.costing import EXCL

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
