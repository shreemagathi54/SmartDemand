from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from common.core import NotFoundError
from common.scl.applied import co_movement
from predictions import logic as fs
from sales_data import logic as sales
from shop_settings import products as cat
from stock_optimizer import logic as rs


OUT_OF_STOCK, BELOW_SAFETY, SHORT_NEXT_MONTH, NO_FORECAST, OK = (
    "OUT_OF_STOCK", "BELOW_SAFETY", "SHORT_NEXT_MONTH", "NO_FORECAST", "OK")
STATUS_TEXT = {
    OUT_OF_STOCK: "Out of stock",
    BELOW_SAFETY: "Below safety stock",
    SHORT_NEXT_MONTH: "May run short next month",
    NO_FORECAST: "No forecast yet",
    OK: "OK",
}
STATUS_ORDER = [OUT_OF_STOCK, BELOW_SAFETY, SHORT_NEXT_MONTH, NO_FORECAST, OK]


def stock_status(stock: int, on_order: int, safety: int, next_forecast: float | None) -> tuple[str, str]:
    """(code, explanation) for one item — pure, see the module docstring for the rules."""
    available = stock + on_order
    if stock <= 0:
        why = "No units in stock now" + (f"; {on_order} on order." if on_order else ".")
        return OUT_OF_STOCK, why
    if available < safety:
        return BELOW_SAFETY, f"Stock {stock} + on order {on_order} = {available}, below the safety stock of {safety}."
    if next_forecast is None:
        return NO_FORECAST, "No forecast for this item in the latest run, so stock was not compared with demand."
    if available < next_forecast + safety:
        return SHORT_NEXT_MONTH, (f"Stock {stock} + on order {on_order} = {available} is less than next month's "
                                  f"forecast {next_forecast:.0f} + safety stock {safety}.")
    return OK, f"Stock {stock} + on order {on_order} covers next month's forecast {next_forecast:.0f} + safety {safety}."


def _months_back(n: int, today: date) -> list[str]:
    start = today.year * 12 + today.month - 1 - n
    return [f"{m // 12:04d}-{m % 12 + 1:02d}" for m in range(start, start + n)]


def latest_forecast(conn) -> dict[str, Any] | None:
    run_id = fs.latest_run_id(conn)
    if run_id is None:
        return None
    run, rows = fs.get_run(conn, run_id), fs.run_summary(conn, run_id)
    warnings = [{"sku": r["sku"], "item": f"{r['product_name']} / {r['label']}", "code": f["code"],
                 "severity": f["severity"], "message": f["message"]} for r in rows for f in r["flags"]]
    return {"run_id": run_id, "created_at": run["created_at"], "as_of_month": run["as_of_month"],
            "algorithm_version": run["algorithm_version"],
            "tested": sum(r["status"] == "TESTED" for r in rows), "untested": sum(r["status"] == "UNTESTED" for r in rows),
            "no_data": sum(r["status"] == "NO_DATA" for r in rows),
            "next_month": {r["variant_id"]: (r["forecasts"][0]["forecast_qty"] if r["forecasts"] else None) for r in rows},
            "flags": warnings, "rows": rows}


def latest_plan(conn, latest_forecast_id: int | None) -> dict[str, Any] | None:
    plans = rs.list_plans(conn)
    if not plans:
        return None
    plan = rs.get_plan(conn, plans[0]["id"])
    return {"run_id": plan["id"], "status": plan["status"], "created_at": plan["created_at"],
            "budget_paise": plan["budget_paise"], "spend_paise": plan["totals"]["effective_budget_paise"],
            "buying": sum(ln["effective_qty"] > 0 for ln in plan["lines"]), "unmet": len(plan["unmet"]),
            "forecast_run_id": plan["forecast_run_id"],
            "stale": latest_forecast_id is not None and plan["forecast_run_id"] != latest_forecast_id}


def sales_trend(conn, months: int = 12, today: date | None = None) -> list[dict[str, Any]]:
    """Total quantity per month, split by source (dated sales vs owner's monthly totals)."""
    window = _months_back(months, today or date.today())
    totals: dict[tuple[str, str], int] = defaultdict(int)
    for r in sales.monthly_series(conn, month_from=window[0], month_to=window[-1]):
        totals[(r["month"], r["source"])] += r["quantity"]
    return [{"month": m, "source": s, "quantity": totals[(m, s)]}
            for m in window for s in (sales.TRANSACTIONS, sales.MONTHLY_TOTAL) if totals.get((m, s))]


def demand_patterns(conn, today: date | None = None) -> dict[str, Any] | None:
    """Which active items rise and fall together over the last 12 complete months.

    Correlation matrix of the items' monthly sales -> eigenvalues and eigenvectors by the Jacobi rotation
    method (the dominant pair is cross-checked with the power method). λ1/k = share of the month-to-month
    variation explained by one shop-wide pattern; the first eigenvector = how closely each item follows it;
    the sign of the second eigenvector splits the items into two groups that move in opposite directions.
    Up to 8 best-selling items with some variation are used. None when there is too little data."""
    months = _months_back(12, today or date.today())
    active = {v["id"]: v for v in cat.search_variants(conn) if v["status"] == "ACTIVE"}
    qty: dict[int, dict[str, float]] = defaultdict(dict)
    for r in sales.monthly_series(conn, month_from=months[0], month_to=months[-1]):
        if r["variant_id"] in active:
            qty[r["variant_id"]][r["month"]] = float(r["quantity"])
    recorded = sorted({m for q in qty.values() for m in q})
    if not recorded:
        return None
    months = [m for m in months if m >= recorded[0]]            # from the first month with any sales
    series = {active[vid]["sku"]: [q.get(m, 0.0) for m in months] for vid, q in qty.items()}
    cm = co_movement(series, months)
    if cm is None:
        return None
    names = {v["sku"]: f"{v['product_name']} / {v['label']}" for v in active.values()}
    v1 = cm.eigenvectors[0]
    v2 = cm.eigenvectors[1] if len(cm.eigenvectors) > 1 else [0.0] * len(cm.labels)
    second_share = cm.eigenvalues[1] / len(cm.labels) if len(cm.eigenvalues) > 1 else 0.0
    # v1_i·√λ1 is the correlation between item i and the shared pattern (a value in −1…1)
    sign = 1.0 if sum(v1) >= 0 else -1.0
    items = [{"sku": s, "item": names.get(s, s), "follows_shared": sign * v1[i] * cm.eigenvalues[0] ** 0.5,
              "group": "A" if v2[i] >= 0 else "B", "total": sum(series[s])} for i, s in enumerate(cm.labels)]
    items.sort(key=lambda r: -r["follows_shared"])
    return {"months": months, "items": items, "correlation": cm.correlation, "labels": cm.labels,
            "eigenvalues": cm.eigenvalues, "shared_share": cm.shared_share, "second_share": second_share,
            "jacobi": cm.jacobi, "power": cm.power}


def overview(conn, today: date | None = None) -> dict[str, Any]:
    items = cat.search_variants(conn)
    fc = latest_forecast(conn)
    next_month = fc["next_month"] if fc else {}
    stock_rows = []
    for v in items:
        if v["status"] != "ACTIVE":
            continue
        code, why = stock_status(v["stock_qty"], v["on_order_qty"], v["safety_stock"], next_month.get(v["id"]))
        stock_rows.append({"variant_id": v["id"], "sku": v["sku"], "item": f"{v['product_name']} / {v['label']}",
                           "category": v["category_name"], "stock": v["stock_qty"], "on_order": v["on_order_qty"],
                           "safety": v["safety_stock"], "next_forecast": next_month.get(v["id"]),
                           "status": code, "status_text": STATUS_TEXT[code], "why": why})
    stock_rows.sort(key=lambda r: (STATUS_ORDER.index(r["status"]), r["sku"]))
    counts = {code: sum(r["status"] == code for r in stock_rows) for code in STATUS_ORDER}
    current = fs.current_month(today)
    return {
        "items": {"active": sum(v["status"] == "ACTIVE" for v in items),
                  "paused": sum(v["status"] == "PAUSED" for v in items),
                  "discontinued": sum(v["status"] == "DISCONTINUED" for v in items)},
        "stock": stock_rows, "counts": counts,
        "attention": [r for r in stock_rows if r["status"] in (OUT_OF_STOCK, BELOW_SAFETY, SHORT_NEXT_MONTH)],
        "forecast": fc,
        "forecast_outdated": bool(fc) and fc["as_of_month"] < current,
        "current_month": current,
        "plan": latest_plan(conn, fc["run_id"] if fc else None),
        "trend": sales_trend(conn, today=today),
    }


def item_history_and_forecast(conn, variant_id: int, run_id: int | None) -> dict[str, list[dict[str, Any]]]:
    """Recorded monthly sales (with source) and, if available, the run's forecast with its range."""
    history = [{"month": r["month"], "quantity": r["quantity"], "source": r["source"]}
               for r in sales.monthly_series(conn, variant_id=variant_id)]
    forecast = []
    if run_id is not None:
        try:
            forecast = [{"month": f["target_month"], "quantity": f["forecast_qty"], "low": f["range_low"],
                         "high": f["range_high"]} for f in fs.variant_detail(conn, run_id, variant_id)["forecasts"]]
        except NotFoundError:      # item not in that run (added later): history only
            forecast = []
    return {"history": history, "forecast": forecast}
