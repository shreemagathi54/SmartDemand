"""CSV / Excel exports of sales data.

The first columns of the transaction and monthly-total exports are exactly the import template
columns (sku, date|month, quantity[, unit_price]), so an export can be re-imported unchanged
(round trip). Extra columns (product, variant, source) are informational and ignored on import.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from smartshop.core.errors import ValidationError
from smartshop.io import tabular
from smartshop.services import sales_service as sales


def _rupees(paise: int | None) -> str:
    return "" if paise is None else f"{paise // 100}.{paise % 100:02d}"


def _source(row: dict[str, Any]) -> str:
    return f"import: {row['import_file']} row {row['source_row']}" if row.get("import_batch_id") else "manual entry"


def _pack(headers: list[str], rows: list[list[Any]], fmt: str, stem: str, sheet: str) -> tuple[str, bytes]:
    if fmt == "csv":
        return f"{stem}.csv", tabular.write_csv(headers, rows)
    if fmt == "xlsx":
        return f"{stem}.xlsx", tabular.write_xlsx(headers, rows, sheet)
    raise ValidationError("Format", "choose csv or xlsx")


def export_transactions(conn, fmt: str = "csv", include_voided: bool = False, **filters: Any) -> tuple[str, bytes]:
    rows = sales.list_transactions(conn, include_voided=include_voided, **filters)
    headers = ["sku", "date", "quantity", "unit_price", "product", "variant", "source"]
    if include_voided:
        headers += ["voided", "void_reason"]
    out = []
    for r in rows:
        line = [r["sku"], date.fromisoformat(r["sale_date"]) if fmt == "xlsx" else r["sale_date"], r["quantity"],
                _rupees(r["unit_price_paise"]), r["product_name"], r["label"], _source(r)]
        if include_voided:
            line += ["yes" if r["voided_at"] else "", r["void_reason"]]
        out.append(line)
    return _pack(headers, out, fmt, "sales_transactions", "Dated sales")


def export_monthly_totals(conn, fmt: str = "csv", **filters: Any) -> tuple[str, bytes]:
    rows = sales.list_totals(conn, **filters)
    headers = ["sku", "month", "quantity", "product", "variant", "source"]
    out = [[r["sku"], r["month"], r["quantity"], r["product_name"], r["label"], _source(r)] for r in rows]
    return _pack(headers, out, fmt, "monthly_sales_totals", "Monthly totals")


def export_monthly_series(conn, fmt: str = "csv", **filters: Any) -> tuple[str, bytes]:
    """One figure per item-month, whichever source it came from — what forecasting will use."""
    rows = sales.monthly_series(conn, **filters)
    headers = ["sku", "product", "variant", "month", "quantity", "source_mode", "entries"]
    out = [[r["sku"], r["product_name"], r["label"], r["month"], r["quantity"], sales.SOURCE_LABELS[r["source"]],
            r["entry_count"]] for r in rows]
    return _pack(headers, out, fmt, "monthly_sales_series", "Monthly series")
