"""Timed checks for NFR-06 and the import criterion (ACCEPTANCE_CRITERIA P4/P5).

The limits are the spec's limits: a 10 000-row import in under 15 s, and forecast plus recommendation for
500 variants x 12 months in under 10 s. The measured times are printed (pytest -s or -rP) so that the
report can state them together with the machine. Synthetic data, fixed random seed.
"""

from __future__ import annotations

import platform
import random
import time
from datetime import date, timedelta

from smartshop.services import catalogue_service as cat
from smartshop.services import forecast_service as fs
from smartshop.services import import_service as imp
from smartshop.services import recommendation_service as rs
from smartshop.services import sales_service as sales
from smartshop.services import settings_service as st
from smartshop.services import supplier_service as sup

MACHINE = f"{platform.processor() or platform.machine()} · Python {platform.python_version()}"


def test_10k_row_import_under_15_seconds(conn):
    rng = random.Random(1)
    pid = cat.create_product(conn, cat.create_category(conn, "Pens"), "Pen")
    skus = [f"SKU-{i:03d}" for i in range(50)]
    for s in skus:
        cat.create_variant(conn, pid, s, s, 0.01)
    start = date(2024, 1, 1)
    rows = ["sku,date,quantity"] + [f"{rng.choice(skus)},{start + timedelta(days=rng.randrange(600))},{rng.randint(1, 20)}"
                                    for _ in range(10_000)]
    data = ("\n".join(rows) + "\n").encode()
    t = time.perf_counter()
    pv = imp.preview_import(conn, imp.TX, "big.csv", data)
    res = imp.commit_import(conn, imp.TX, "big.csv", data, accept_warnings=True)
    elapsed = time.perf_counter() - t
    print(f"\n10k-row import (preview + commit): {elapsed:.2f} s on {MACHINE}")
    assert not pv.errors and res.inserted == 10_000
    assert conn.execute("SELECT COUNT(*) FROM sales_transaction").fetchone()[0] == 10_000
    assert elapsed < 15


def test_500_variants_forecast_and_plan_under_10_seconds(conn):
    rng = random.Random(1)
    pid = cat.create_product(conn, cat.create_category(conn, "Mix"), "Item")
    sid = sup.create_supplier(conn, "S")
    t0 = date.today()
    months = [f"{(t0.year * 12 + t0.month - 1 - k) // 12:04d}-{(t0.year * 12 + t0.month - 1 - k) % 12 + 1:02d}"
              for k in range(12, 0, -1)]
    for i in range(500):
        v = cat.create_variant(conn, pid, f"V{i:03d}", f"v{i}", 0.02, safety_stock=rng.randint(0, 10))
        sup.add_offer(conn, v, sid, rng.randint(100, 5000), 1800, pack_size=rng.choice([1, 5, 10, 12]))
        for m in months:
            sales.set_monthly_total(conn, v, m, rng.randint(0, 80))
    st.update_settings(conn, storage_capacity_litres=500, default_budget_paise=5_000_000)
    t = time.perf_counter()
    run = fs.run_forecast(conn)
    plan = rs.create_plan(conn, rs.PlanOptions(forecast_run_id=run.run_id))
    elapsed = time.perf_counter() - t
    print(f"\n500 x 12 forecast + evaluation + plan: {elapsed:.2f} s on {MACHINE}")
    assert len(fs.run_summary(conn, run.run_id)) == 500 and plan.lines == 500
    assert rs.get_plan(conn, plan.run_id)["effective_violations"] == []
    assert elapsed < 10
