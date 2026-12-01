"""Stock ledger use cases: opening stock, manual adjustments, physical counts (reconciliation).

* Current stock is the sum of ledger movements; nothing overwrites it (D-015).
* Manual adjustments and count differences require a reason and are audited.
* Each form submission carries a one-time `submission_key`; repeating it returns the
  original result instead of applying the change twice (D-033).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any

from smartshop.core import validation as v
from smartshop.core.errors import ValidationError
from smartshop.db.connection import transaction
from smartshop.db.repositories import audit
from smartshop.db.repositories import catalogue as cat_repo
from smartshop.db.repositories import inventory as repo
from smartshop.services._common import require

MIN_REASON_LEN = 3
MAX_ADJUST = 1_000_000


@dataclass(frozen=True)
class MovementResult:
    movement_id: int
    stock_after: int
    duplicate: bool = False


@dataclass(frozen=True)
class CountResult:
    count_id: int
    counted_qty: int
    system_qty: int
    difference: int
    movement_id: int | None
    duplicate: bool = False


def _reason(value: str) -> str:
    reason = v.text("Reason", value, max_len=300)
    if len(reason) < MIN_REASON_LEN:
        raise ValidationError("Reason", "explain the correction in a few words (e.g. 'damaged in rain')")
    return reason


def _key(value: str | None) -> str | None:
    return v.text("Submission key", value, max_len=64) if value else None


def current_stock(conn: sqlite3.Connection, variant_id: int) -> int:
    return repo.current_stock(conn, variant_id)


def record_opening_stock(conn, variant_id: int, quantity: int, on_date: str | date | None = None,
                         submission_key: str | None = None) -> MovementResult:
    quantity = v.integer("Opening stock", quantity, minimum=1, maximum=MAX_ADJUST)
    day = v.iso_date("Date", on_date or date.today())
    key = _key(submission_key)
    with transaction(conn):
        if key and (prior := repo.find_movement_by_submission(conn, key)):
            return MovementResult(prior["id"], repo.current_stock(conn, variant_id), duplicate=True)
        require(cat_repo.get_variant(conn, variant_id), "Variant", variant_id)
        if repo.movement_count(conn, variant_id):
            raise ValidationError("Opening stock", "this variant already has stock records; use a stock count instead")
        mid = repo.insert_movement(conn, variant_id, day, quantity, "OPENING", reason="Opening stock",
                                   submission_key=key)
        audit.record(conn, "stock_movement", mid, "CREATE",
                     after={"variant_id": variant_id, "kind": "OPENING", "qty_change": quantity, "date": day})
        return MovementResult(mid, repo.current_stock(conn, variant_id))


def adjust_stock(conn, variant_id: int, qty_change: int, reason: str, on_date: str | date | None = None,
                 submission_key: str | None = None) -> MovementResult:
    """Manual correction (+ found / − damaged, lost, used in shop). Reason mandatory."""
    qty_change = v.integer("Quantity change", qty_change, minimum=-MAX_ADJUST, maximum=MAX_ADJUST)
    if qty_change == 0:
        raise ValidationError("Quantity change", "cannot be zero")
    reason = _reason(reason)
    day = v.iso_date("Date", on_date or date.today())
    key = _key(submission_key)
    with transaction(conn):
        if key and (prior := repo.find_movement_by_submission(conn, key)):
            return MovementResult(prior["id"], repo.current_stock(conn, prior["variant_id"]), duplicate=True)
        variant = require(cat_repo.get_variant(conn, variant_id), "Variant", variant_id)
        before = repo.current_stock(conn, variant_id)
        if before + qty_change < 0:
            raise ValidationError("Quantity change",
                                  f"would make stock of {variant['sku']} negative ({before} + {qty_change}); "
                                  "do a stock count if the records are wrong")
        mid = repo.insert_movement(conn, variant_id, day, qty_change, "ADJUSTMENT", reason=reason, submission_key=key)
        audit.record(conn, "stock_movement", mid, "ADJUST",
                     before={"stock": before}, after={"stock": before + qty_change, "qty_change": qty_change,
                                                     "date": day}, reason=reason)
        return MovementResult(mid, before + qty_change)


def record_stock_count(conn, variant_id: int, counted_qty: int, count_date: str | date | None = None,
                       reason: str = "", submission_key: str | None = None) -> CountResult:
    """Physical count. Difference vs the ledger *as of the count date* becomes a RECONCILIATION movement."""
    counted_qty = v.integer("Counted quantity", counted_qty, minimum=0, maximum=MAX_ADJUST)
    day = v.iso_date("Count date", count_date or date.today())
    key = _key(submission_key)
    with transaction(conn):
        if key and (prior := repo.find_stock_count_by_submission(conn, key)):
            m = repo.movement_for_count(conn, prior["id"])
            return CountResult(prior["id"], prior["counted_qty"], prior["system_qty"],
                               prior["counted_qty"] - prior["system_qty"], m["id"] if m else None, duplicate=True)
        variant = require(cat_repo.get_variant(conn, variant_id), "Variant", variant_id)
        latest = repo.latest_count_date(conn, variant_id)
        if latest and day < latest:
            raise ValidationError("Count date", f"a later count already exists ({latest}); counts must be in date order")
        system_qty = repo.stock_as_of(conn, variant_id, day)
        difference = counted_qty - system_qty
        clean_reason = _reason(reason) if difference else v.text("Reason", reason, max_len=300, required=False)
        cid = repo.insert_stock_count(conn, variant_id, day, counted_qty, system_qty, clean_reason, key)
        movement_id = None
        if difference:
            movement_id = repo.insert_movement(conn, variant_id, day, difference, "RECONCILIATION",
                                               reason=clean_reason, stock_count_id=cid)
        audit.record(conn, "stock_count", cid, "COUNT",
                     before={"system_qty": system_qty},
                     after={"counted_qty": counted_qty, "difference": difference, "date": day, "sku": variant["sku"]},
                     reason=clean_reason)
        return CountResult(cid, counted_qty, system_qty, difference, movement_id)


def movement_history(conn, variant_id: int) -> list[dict[str, Any]]:
    return repo.movements_for_variant(conn, variant_id)


def count_history(conn, variant_id: int) -> list[dict[str, Any]]:
    return repo.counts_for_variant(conn, variant_id)
