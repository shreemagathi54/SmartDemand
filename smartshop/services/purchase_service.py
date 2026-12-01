"""Purchases: what was actually ordered, paid and received (actual cost history, FR-14).

Actual costs are stored on purchase lines at the time of purchase and never change when
the supplier price list (estimates) is edited later. Receiving a purchase adds stock once.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from smartshop.core import validation as v
from smartshop.core.errors import ValidationError
from smartshop.db.connection import transaction
from smartshop.db.repositories import audit
from smartshop.db.repositories import catalogue as cat_repo
from smartshop.db.repositories import inventory as inv_repo
from smartshop.db.repositories import purchases as repo
from smartshop.db.repositories import suppliers as sup_repo
from smartshop.services._common import require
from smartshop.services.supplier_service import MAX_UNIT_COST_PAISE, pack_rule_warnings


@dataclass(frozen=True)
class PurchaseResult:
    purchase_id: int
    duplicate: bool = False
    warnings: list[str] = field(default_factory=list)


def create_purchase(conn: sqlite3.Connection, supplier_id: int, order_date: str | date,
                    lines: list[dict[str, Any]], notes: str = "", submission_key: str | None = None) -> PurchaseResult:
    """lines: [{variant_id, quantity, actual_unit_cost_paise, gst_rate_bp}] — costs as on the invoice."""
    day = v.iso_date("Order date", order_date)
    notes = v.text("Notes", notes, max_len=500, required=False)
    key = v.text("Submission key", submission_key, max_len=64) if submission_key else None
    if not lines:
        raise ValidationError("Lines", "add at least one item")
    clean = []
    for i, line in enumerate(lines, start=1):
        clean.append({
            "variant_id": v.integer(f"Line {i} item", line.get("variant_id"), minimum=1),
            "quantity": v.integer(f"Line {i} quantity", line.get("quantity"), minimum=1, maximum=1_000_000),
            "actual_unit_cost_paise": v.integer(f"Line {i} unit cost (paise)", line.get("actual_unit_cost_paise"),
                                                minimum=0, maximum=MAX_UNIT_COST_PAISE),
            "gst_rate_bp": v.integer(f"Line {i} GST (basis points)", line.get("gst_rate_bp", 0), minimum=0, maximum=10000),
        })
    ids = [c["variant_id"] for c in clean]
    if len(set(ids)) != len(ids):
        raise ValidationError("Lines", "the same item appears twice; combine the quantities into one line")

    with transaction(conn):
        if key and (prior := repo.find_purchase_by_submission(conn, key)):
            return PurchaseResult(prior["id"], duplicate=True)
        supplier = require(sup_repo.get_supplier(conn, supplier_id), "Supplier", supplier_id)
        if not supplier["is_active"]:
            raise ValidationError("Supplier", f"'{supplier['name']}' is inactive")
        warnings = []
        for c in clean:
            variant = require(cat_repo.get_variant(conn, c["variant_id"]), "Variant", c["variant_id"])
            if variant["status"] == "DISCONTINUED":
                raise ValidationError("Lines", f"{variant['sku']} is discontinued")
            offer = sup_repo.find_offer(conn, c["variant_id"], supplier_id)
            if offer:
                warnings += [f"{variant['sku']}: {w}" for w in pack_rule_warnings(offer, c["quantity"])]
        pid = repo.insert_purchase(conn, supplier_id, day, notes, key)
        for c in clean:
            repo.insert_purchase_line(conn, pid, c["variant_id"], c["quantity"], c["actual_unit_cost_paise"],
                                      c["gst_rate_bp"])
        audit.record(conn, "purchase", pid, "CREATE",
                     after={"supplier_id": supplier_id, "order_date": day, "lines": clean})
    return PurchaseResult(pid, warnings=warnings)


def receive_purchase(conn, purchase_id: int, received_date: str | date | None = None) -> int:
    """Mark received and add stock for every line. Refuses a second receive (no double stock)."""
    with transaction(conn):
        purchase = require(repo.get_purchase(conn, purchase_id), "Purchase", purchase_id)
        if purchase["status"] != "ORDERED":
            raise ValidationError("Purchase", f"purchase {purchase_id} is already {purchase['status'].lower()}")
        day = v.iso_date("Received date", received_date or date.today())
        if day < purchase["order_date"]:
            raise ValidationError("Received date", "cannot be before the order date")
        lines = repo.purchase_lines(conn, purchase_id)
        for line in lines:
            inv_repo.insert_movement(conn, line["variant_id"], day, line["quantity"], "PURCHASE_RECEIPT",
                                     reason=f"Purchase {purchase_id}", purchase_line_id=line["id"])
        repo.set_purchase_status(conn, purchase_id, "RECEIVED", day, purchase["notes"])
        audit.record(conn, "purchase", purchase_id, "RECEIVE", {"status": "ORDERED"},
                     {"status": "RECEIVED", "received_date": day, "lines": len(lines)})
    return len(lines)


def cancel_purchase(conn, purchase_id: int, reason: str) -> None:
    reason = v.text("Reason", reason, max_len=300)
    with transaction(conn):
        purchase = require(repo.get_purchase(conn, purchase_id), "Purchase", purchase_id)
        if purchase["status"] != "ORDERED":
            raise ValidationError("Purchase", f"only open orders can be cancelled (this one is {purchase['status'].lower()})")
        notes = (purchase["notes"] + " | " if purchase["notes"] else "") + f"Cancelled: {reason}"
        repo.set_purchase_status(conn, purchase_id, "CANCELLED", None, notes)
        audit.record(conn, "purchase", purchase_id, "CANCEL", {"status": "ORDERED"}, {"status": "CANCELLED"}, reason)


def list_purchases(conn, status: str | None = None) -> list[dict[str, Any]]:
    return repo.list_purchases(conn, status)


def purchase_lines(conn, purchase_id: int) -> list[dict[str, Any]]:
    return repo.purchase_lines(conn, purchase_id)


def actual_cost_history(conn, variant_id: int) -> list[dict[str, Any]]:
    return repo.actual_cost_history(conn, variant_id)
