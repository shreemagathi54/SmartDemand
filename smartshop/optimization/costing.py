"""Line costs in integer paise with an explicit GST price basis (D-002, D-003, D-047).

Price basis of a unit price:
  EXCL — the price does not include GST (GST is added on top);
  INCL — the price already includes GST (GST is the part inside it).
GST is computed once per LINE (quantity × price), rounded half-up to the nearest paisa:
  EXCL: excl = q·p;            gst = round(excl · r / 10000);          cash = excl + gst
  INCL: cash = q·p;            gst = round(cash · r / (10000 + r));    excl = cash − gst
(r = GST rate in basis points, 18 % = 1800.) The amount checked against the budget is the cash
amount when GST is included in the plan, otherwise the amount excluding GST.
"""

from __future__ import annotations

from dataclasses import dataclass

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
