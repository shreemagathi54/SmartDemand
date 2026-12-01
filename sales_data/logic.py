"""Sales rules (one source per item and month), corrections and exports.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from common import core as v
from common import files as tabular
from common import repositories as audit
from common import repositories as cat_repo
from common import repositories as inv_repo
from common import repositories as repo
from common.audit import require
from common.core import SmartShopError, ValidationError
from common.database import transaction
from common.files import month_label, parse_month


# ================================================================== sales rules
TRANSACTIONS, MONTHLY_TOTAL, NONE = "TRANSACTIONS", "MONTHLY_TOTAL", "NONE"
SOURCE_LABELS = {TRANSACTIONS: "Dated sales (summed)", MONTHLY_TOTAL: "Monthly total", NONE: "No data"}


class SourceConflictError(SmartShopError):
    """The variant-month already uses the other source."""


@dataclass(frozen=True)
class SaleResult:
    transaction_id: int
    duplicate: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class MonthState:
    variant_id: int
    month: str
    source: str
    quantity: int | None
    transaction_count: int


def _month(value: Any, field_name: str = "Month", today: date | None = None) -> str:
    try:
        m = parse_month(value)
    except ValueError as exc:
        raise ValidationError(field_name, str(exc)) from None
    now = today or date.today()
    if m > f"{now.year:04d}-{now.month:02d}":
        raise ValidationError(field_name, f"{month_label(m)} is in the future")
    return m


def month_state(conn: sqlite3.Connection, variant_id: int, month: str) -> MonthState:
    txs = repo.active_transactions_in_month(conn, variant_id, month)
    if txs:
        return MonthState(variant_id, month, TRANSACTIONS, sum(t["quantity"] for t in txs), len(txs))
    total = repo.get_total(conn, variant_id, month)
    if total:
        return MonthState(variant_id, month, MONTHLY_TOTAL, total["quantity"], 0)
    return MonthState(variant_id, month, NONE, None, 0)


def describe_conflict(sku: str, state: MonthState) -> str:
    if state.source == TRANSACTIONS:
        return (f"{month_label(state.month)} for {sku} already has {state.transaction_count} dated sale(s) totalling "
                f"{state.quantity}. That month is counted from dated sales, so a monthly total would double-count. "
                "Add or correct dated sales instead, or use 'Replace month with a total' (voids the dated sales).")
    return (f"{month_label(state.month)} for {sku} already has a monthly total of {state.quantity}. "
            "Adding dated sales on top would double-count. Edit the monthly total instead, or clear it first.")


# ---------------------------------------------------------------- dated transactions
def add_transaction(conn, variant_id: int, sale_date: str | date, quantity: int, unit_price_paise: int | None = None,
                    reduce_stock: bool = False, submission_key: str | None = None, today: date | None = None) -> SaleResult:
    day = v.iso_date("Sale date", sale_date, today=today)
    quantity = v.integer("Quantity", quantity, minimum=1, maximum=1_000_000)
    if unit_price_paise is not None:
        unit_price_paise = v.integer("Unit price (paise)", unit_price_paise, minimum=0)
    key = v.text("Submission key", submission_key, max_len=64) if submission_key else None
    with transaction(conn):
        if key and (prior := repo.find_transaction_by_submission(conn, key)):
            return SaleResult(prior["id"], duplicate=True)
        variant = require(cat_repo.get_variant(conn, variant_id), "Variant", variant_id)
        state = month_state(conn, variant_id, day[:7])
        if state.source == MONTHLY_TOTAL:
            raise SourceConflictError(describe_conflict(variant["sku"], state))
        warnings = []
        if variant["status"] != "ACTIVE":
            warnings.append(f"{variant['sku']} is {variant['status'].lower()}; sale recorded anyway.")
        if repo.count_identical_active(conn, variant_id, day, quantity):
            warnings.append("An identical sale (same item, date and quantity) already exists — check it is not a repeat.")
        tid = repo.insert_transaction(conn, variant_id, day, quantity, unit_price_paise, submission_key=key)
        if reduce_stock:
            stock_before = inv_repo.current_stock(conn, variant_id)
            inv_repo.insert_movement(conn, variant_id, day, -quantity, "SALE", reason=f"Sale #{tid}",
                                     sales_transaction_id=tid)
            if stock_before - quantity < 0:
                warnings.append(f"Recorded stock is now {stock_before - quantity} (below zero); do a stock count.")
        audit.record(conn, "sales_transaction", tid, "CREATE",
                     after={"variant_id": variant_id, "sku": variant["sku"], "sale_date": day, "quantity": quantity,
                            "unit_price_paise": unit_price_paise, "reduced_stock": reduce_stock})
    return SaleResult(tid, warnings=warnings)


def void_transaction(conn, tx_id: int, reason: str) -> None:
    """Cancel a wrong sale but keep it in history. If it reduced stock, the stock is added back."""
    reason = v.text("Reason", reason, max_len=300)
    with transaction(conn):
        tx = require(repo.get_transaction(conn, tx_id), "Sale", tx_id)
        if tx["voided_at"]:
            raise ValidationError("Sale", f"sale #{tx_id} is already voided")
        repo.void_transaction(conn, tx_id, reason)
        moved = inv_repo.sale_reduced_stock(conn, tx_id)
        if moved:
            inv_repo.insert_movement(conn, tx["variant_id"], date.today().isoformat(), tx["quantity"], "ADJUSTMENT",
                                     reason=f"Sale #{tx_id} voided: {reason}")
        audit.record(conn, "sales_transaction", tx_id, "VOID", before={"quantity": tx["quantity"],
                     "sale_date": tx["sale_date"], "sku": tx["sku"]}, after={"voided": True,
                     "stock_restored": bool(moved)}, reason=reason)


def correct_transaction(conn, tx_id: int, reason: str, *, sale_date: str | date | None = None,
                        quantity: int | None = None, unit_price_paise: int | None = None,
                        today: date | None = None) -> SaleResult:
    """Edit = void the old entry + add a corrected one, in one transaction (history kept)."""
    with transaction(conn):
        old = require(repo.get_transaction(conn, tx_id), "Sale", tx_id)
        if old["voided_at"]:
            raise ValidationError("Sale", f"sale #{tx_id} is voided and cannot be corrected")
        reduced = inv_repo.sale_reduced_stock(conn, tx_id)
        void_transaction(conn, tx_id, f"Corrected: {v.text('Reason', reason, max_len=250)}")
        new = add_transaction(conn, old["variant_id"], sale_date or old["sale_date"],
                              quantity if quantity is not None else old["quantity"],
                              unit_price_paise if unit_price_paise is not None else old["unit_price_paise"],
                              reduce_stock=reduced, today=today)
        audit.record(conn, "sales_transaction", new.transaction_id, "CORRECTS", before={"replaces": tx_id},
                     after={"transaction_id": new.transaction_id}, reason=reason)
    return new


# ---------------------------------------------------------------- monthly totals
def set_monthly_total(conn, variant_id: int, month: Any, quantity: int, today: date | None = None) -> dict[str, Any]:
    """Create or edit the total for a month. Refused if the month is counted from dated sales."""
    m = _month(month, today=today)
    quantity = v.integer("Monthly quantity", quantity, minimum=0, maximum=10_000_000)
    with transaction(conn):
        variant = require(cat_repo.get_variant(conn, variant_id), "Variant", variant_id)
        state = month_state(conn, variant_id, m)
        if state.source == TRANSACTIONS:
            raise SourceConflictError(describe_conflict(variant["sku"], state))
        existing = repo.get_total(conn, variant_id, m)
        if existing:
            if existing["quantity"] == quantity:
                return {"action": "unchanged", "quantity": quantity}
            repo.update_total(conn, existing["id"], quantity, None, None)
            audit.record(conn, "monthly_sales_total", existing["id"], "UPDATE", {"quantity": existing["quantity"]},
                         {"quantity": quantity}, f"{variant['sku']} {m}")
            return {"action": "updated", "before": existing["quantity"], "quantity": quantity}
        tid = repo.insert_total(conn, variant_id, m, quantity)
        audit.record(conn, "monthly_sales_total", tid, "CREATE", after={"sku": variant["sku"], "month": m,
                                                                       "quantity": quantity})
        return {"action": "created", "quantity": quantity}


def clear_monthly_total(conn, variant_id: int, month: Any, reason: str) -> None:
    m = _month(month)
    reason = v.text("Reason", reason, max_len=300)
    with transaction(conn):
        variant = require(cat_repo.get_variant(conn, variant_id), "Variant", variant_id)
        existing = repo.get_total(conn, variant_id, m)
        if not existing:
            raise ValidationError("Month", f"{month_label(m)} has no monthly total for {variant['sku']}")
        repo.delete_total(conn, existing["id"])
        audit.record(conn, "monthly_sales_total", existing["id"], "DELETE",
                     before={"sku": variant["sku"], "month": m, "quantity": existing["quantity"]}, reason=reason)


def replace_month_with_total(conn, variant_id: int, month: Any, quantity: int, reason: str,
                             today: date | None = None) -> int:
    """Explicitly switch a month from dated sales to one total: voids those sales (kept in history)."""
    m = _month(month, today=today)
    reason = v.text("Reason", reason, max_len=250)
    with transaction(conn):
        require(cat_repo.get_variant(conn, variant_id), "Variant", variant_id)
        voided = 0
        for tx in repo.active_transactions_in_month(conn, variant_id, m):
            void_transaction(conn, tx["id"], f"Month replaced by total: {reason}")
            voided += 1
        set_monthly_total(conn, variant_id, m, quantity, today=today)
    return voided


# ---------------------------------------------------------------- reading
def monthly_series(conn, variant_id: int | None = None, month_from: str | None = None,
                   month_to: str | None = None) -> list[dict[str, Any]]:
    return repo.monthly_series(conn, variant_id, month_from, month_to)


def list_transactions(conn, **filters: Any) -> list[dict[str, Any]]:
    return repo.list_transactions(conn, **filters)


def list_totals(conn, **filters: Any) -> list[dict[str, Any]]:
    return repo.list_totals(conn, **filters)


def list_import_batches(conn) -> list[dict[str, Any]]:
    return repo.list_batches(conn)


# ================================================================== sales exports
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
    rows = list_transactions(conn, include_voided=include_voided, **filters)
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
    rows = list_totals(conn, **filters)
    headers = ["sku", "month", "quantity", "product", "variant", "source"]
    out = [[r["sku"], r["month"], r["quantity"], r["product_name"], r["label"], _source(r)] for r in rows]
    return _pack(headers, out, fmt, "monthly_sales_totals", "Monthly totals")


def export_monthly_series(conn, fmt: str = "csv", **filters: Any) -> tuple[str, bytes]:
    """One figure per item-month, whichever source it came from — what forecasting will use."""
    rows = monthly_series(conn, **filters)
    headers = ["sku", "product", "variant", "month", "quantity", "source_mode", "entries"]
    out = [[r["sku"], r["product_name"], r["label"], r["month"], r["quantity"], SOURCE_LABELS[r["source"]],
            r["entry_count"]] for r in rows]
    return _pack(headers, out, fmt, "monthly_sales_series", "Monthly series")
