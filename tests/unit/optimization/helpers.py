"""Small builders for synthetic planning items."""

from smartshop.optimization.costing import EXCL
from smartshop.optimization.model import Offer, PlanItem, PlanSettings


def item(vid=1, sku=None, forecast=(30, 30, 30), stock=0, on_order=0, safety=0, price=1000, gst=0, basis=EXCL,
         pack=1, min_packs=1, lead=0, litres=0.1, usable=True, status="ACTIVE", offer=True):
    o = Offer(vid, "Synthetic Supplier", price, gst, basis, pack, min_packs, lead, usable) if offer else None
    return PlanItem(vid, sku or f"SKU-{vid}", status, tuple(forecast), stock, on_order, safety, litres, o)


def settings(budget=10_000_000, capacity=10_000.0, review=1, include_gst=True):
    return PlanSettings(budget, capacity, review, include_gst)
