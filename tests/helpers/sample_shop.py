"""TEST DATA ONLY: a seeded stationery shop the automated tests load into their temporary databases.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date

from common.config import DataMode
from common.core import SmartShopError
from common.database import read_mode
from predictions import logic as fs
from sales_data import logic as sales
from shop_settings import products as cat
from shop_settings import purchases as pur
from shop_settings import settings
from shop_settings import stock as inv
from shop_settings import suppliers as sup
from stock_optimizer import logic as rs


# ================================================================== demo
# Deterministic (seeded) stationery-shop demo data and named scenarios (Phase 13,
# basic generator earlier). Writes only to the DEMO database, never REAL.


# ================================================================== sample shop
# A small, deterministic sample stationery shop for the DEMO database.
#
# Built only through the services (same validation as typed-in data). Loads only into an EMPTY database
# whose stored mode is DEMO — never REAL. Same `today` → identical data (seeded random numbers).
# The full named scenarios and checksum tests are Phase 13; this is the basic generator the Phase 0 plan
# allowed earlier, so the pages can be demonstrated and checked with realistic numbers.

SEED = 2026
HISTORY_MONTHS = 12
SCHOOL_REOPENING = 6            # June: Tamil Nadu schools reopen → notebooks and pens spike


class SampleDataRefused(SmartShopError):
    pass


@dataclass(frozen=True)
class Item:
    sku: str
    category: str
    product: str
    label: str
    litres: float
    safety: int
    stock: int
    base: int                 # typical units per month
    season: float             # extra share in the reopening month (0.8 = +80 %)
    history: int = HISTORY_MONTHS
    intermittent: bool = False
    status: str = "ACTIVE"
    unrecorded: tuple[int, ...] = ()   # months (0 = oldest) whose sales were never entered: the forecast
                                       # estimates them by Newton interpolation from the neighbouring months


ITEMS = [
    Item("NB-172-RL", "Notebooks", "Long notebook", "172 pages, ruled", 0.40, 20, 35, 55, 0.9),
    Item("NB-100-UR", "Notebooks", "Long notebook", "100 pages, unruled", 0.25, 15, 60, 30, 0.6, unrecorded=(10,)),
    Item("GP-BLU-05", "Pens", "Gel pen", "Blue 0.5 mm", 0.01, 30, 18, 90, 0.5),
    Item("GP-BLK-05", "Pens", "Gel pen", "Black 0.5 mm", 0.01, 20, 75, 45, 0.5),
    Item("BP-BLU-07", "Pens", "Ball pen", "Blue 0.7 mm", 0.01, 25, 0, 70, 0.4),
    Item("PC-HB-10", "Pencils & erasers", "HB pencil", "Box of 10", 0.06, 8, 22, 14, 0.5, unrecorded=(2, 3)),
    Item("ER-SM", "Pencils & erasers", "Eraser", "Small white", 0.01, 10, 40, 25, 0.3, unrecorded=(4,)),
    Item("CR-24", "Art", "Wax crayons", "24 colours", 0.15, 5, 6, 8, 0.2),
    Item("WC-12", "Art", "Watercolour cakes", "12 colours", 0.10, 2, 5, 3, 0.0, intermittent=True),
    Item("FL-A4-CL", "Files", "Clear file", "A4, transparent", 0.05, 10, 12, 20, 0.0, history=2),
    Item("GL-40", "Files", "Glue stick", "40 g", 0.03, 5, 9, 10, 0.1, status="PAUSED"),
]
SUPPLIERS = [("Erode Wholesale Stationers", "0424 222 1111"), ("Salem Paper Mart", "0427 245 6789"),
             ("Kovai Art Supplies", "")]
# sku: (supplier index, unit cost ₹ excl. GST, GST %, pack size, min packs, lead days, price includes GST)
OFFERS = {
    "NB-172-RL": [(0, 32.00, 12, 12, 1, 3, False), (1, 31.50, 12, 24, 2, 5, False)],
    "NB-100-UR": [(0, 21.00, 12, 12, 1, 3, False)],
    "GP-BLU-05": [(0, 8.50, 18, 10, 2, 3, False)],
    "GP-BLK-05": [(0, 8.50, 18, 10, 2, 3, False)],
    "BP-BLU-07": [(1, 5.90, 18, 20, 1, 4, True)],
    "PC-HB-10": [(1, 48.00, 12, 5, 1, 4, False)],
    "ER-SM": [(0, 3.00, 18, 20, 1, 3, False)],
    "WC-12": [(2, 95.00, 18, 2, 1, 7, False)],
    "FL-A4-CL": [(1, 6.00, 18, 25, 1, 4, False)],
    "GL-40": [(0, 22.00, 18, 12, 1, 3, False)],
    # CR-24 deliberately has no supplier offer: the optimiser must report it as "no usable supplier".
}
DATED_SALES_SKUS = {"GP-BLU-05", "GP-BLK-05", "BP-BLU-07"}     # last 2 months as dated sales, older as totals


def _months(today: date, n: int) -> list[str]:
    start = today.year * 12 + today.month - 1 - n
    return [f"{m // 12:04d}-{m % 12 + 1:02d}" for m in range(start, start + n)]


def _quantity(rng: random.Random, item: Item, month: str) -> int:
    if item.intermittent:
        return rng.choice([0, 0, 0, 2, 5, 0, 1])
    factor = 1 + (item.season if int(month[5:]) == SCHOOL_REOPENING else 0)
    return max(0, round(item.base * factor * rng.uniform(0.85, 1.15)))


def is_empty(conn) -> bool:
    return not cat.search_variants(conn) and not sup.list_suppliers(conn) and not sales.monthly_series(conn)


def load_sample_shop(conn, today: date | None = None, with_forecast_and_plan: bool = True,
                     allow_real: bool = False) -> dict[str, int]:
    """Fill an empty DEMO database. Returns counts of what was created."""
    if read_mode(conn) == DataMode.REAL.value and not allow_real:
        raise SampleDataRefused("Sample data is for tests; it is not loaded into the shop's database.")
    if not is_empty(conn):
        raise SampleDataRefused("The database already has records; sample data is only loaded into an empty one.")
    today = today or date.today()
    rng = random.Random(SEED)
    months = _months(today, HISTORY_MONTHS)
    settings.update_settings(conn, shop_name="Sample Stationery (DEMO)", storage_capacity_litres=60,
                             review_period_months=1, default_budget_paise=800_000)
    supplier_ids = [sup.create_supplier(conn, name, phone) for name, phone in SUPPLIERS]
    categories: dict[str, int] = {}
    products: dict[tuple[str, str], int] = {}
    variant_ids: dict[str, int] = {}
    n_tx = n_totals = 0
    for item in ITEMS:
        cid = categories.get(item.category) or categories.setdefault(item.category, cat.create_category(conn, item.category))
        pid = products.get((item.category, item.product)) or products.setdefault(
            (item.category, item.product), cat.create_product(conn, cid, item.product))
        vid = cat.create_variant(conn, pid, item.sku, item.label, item.litres, safety_stock=item.safety)
        variant_ids[item.sku] = vid
        if item.stock:
            inv.record_opening_stock(conn, vid, item.stock, f"{months[0]}-01")
        for k, month in enumerate(months[-item.history:]):
            qty = _quantity(rng, item, month)          # drawn even if unrecorded: other items stay identical
            if k in item.unrecorded:
                continue
            recent = k >= item.history - 2
            if item.sku in DATED_SALES_SKUS and recent:
                remaining, day = qty, 3
                while remaining > 0:
                    part = min(remaining, rng.randint(3, 12))
                    sales.add_transaction(conn, vid, f"{month}-{day:02d}", part, reduce_stock=False, today=today)
                    remaining -= part
                    day = min(day + rng.randint(1, 4), 28)
                    n_tx += 1
            else:
                sales.set_monthly_total(conn, vid, month, qty, today=today)
                n_totals += 1
        for s_idx, cost, gst, pack, min_packs, lead, incl in OFFERS.get(item.sku, []):
            sup.add_offer(conn, vid, supplier_ids[s_idx], round(cost * 100), gst * 100, pack_size=pack,
                          min_order_packs=min_packs, lead_time_days=lead, price_includes_gst=incl,
                          is_preferred=(s_idx == OFFERS[item.sku][0][0]))
        if item.status != "ACTIVE":
            cat.set_variant_status(conn, vid, item.status, "Sample data: supplier out of stock this month")
    # One open order, so "on order" is visible: 24 unruled notebooks from Erode, not yet received.
    pur.create_purchase(conn, supplier_ids[0], today.isoformat(),
                        [{"variant_id": variant_ids["NB-100-UR"], "quantity": 24, "actual_unit_cost_paise": 2100,
                          "gst_rate_bp": 1200}], notes="Sample open order")
    created = {"items": len(ITEMS), "suppliers": len(SUPPLIERS), "dated_sales": n_tx, "monthly_totals": n_totals}
    if with_forecast_and_plan:
        created["forecast_run"] = fs.run_forecast(conn, note="Sample data", today=today).run_id
        created["plan"] = rs.create_plan(conn, rs.PlanOptions(note="Sample data")).run_id
    return created
