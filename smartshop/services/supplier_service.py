"""Supplier and price-list (supplier offer) use cases.

Two different "availability" ideas are kept apart (DECISION_LOG D-032):
* supplier.is_active = 0      -> the supplier is not used at all (all its offers unusable);
* supplier_offer.is_available -> this supplier cannot supply this variant right now.
Offer prices are ESTIMATES for planning; what was really paid lives in purchase lines.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from smartshop.core import validation as v
from smartshop.core.errors import DuplicateError, HistoryExistsError, ValidationError
from smartshop.db.connection import transaction
from smartshop.db.repositories import audit
from smartshop.db.repositories import catalogue as cat_repo
from smartshop.db.repositories import suppliers as repo
from smartshop.services._common import changed_fields, confirm_matches, friendly_integrity_errors, require

MAX_PACK = 100_000
MAX_LEAD_DAYS = 365
MAX_UNIT_COST_PAISE = 100_000_000  # ₹10 lakh per unit: catches typing mistakes


# ---------------------------------------------------------------- suppliers
def _phone(value: str) -> str:
    phone = v.text("Phone", value, max_len=20, required=False)
    if phone and not all(c.isdigit() or c in "+- ()" for c in phone):
        raise ValidationError("Phone", "use digits, spaces, +, - and brackets only")
    return phone


def create_supplier(conn: sqlite3.Connection, name: str, phone: str = "", notes: str = "") -> int:
    name = v.text("Supplier name", name, max_len=80)
    phone, notes = _phone(phone), v.text("Notes", notes, max_len=500, required=False)
    with transaction(conn):
        if repo.find_supplier_by_name(conn, name):
            raise DuplicateError("Supplier name", f"'{name}' already exists")
        with friendly_integrity_errors("Supplier name", f"'{name}' already exists"):
            sid = repo.insert_supplier(conn, name, phone, notes)
        audit.record(conn, "supplier", sid, "CREATE", after={"name": name, "phone": phone, "notes": notes})
    return sid


def update_supplier(conn, supplier_id: int, *, name: str | None = None, phone: str | None = None,
                    notes: str | None = None) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if name is not None:
        updates["name"] = v.text("Supplier name", name, max_len=80)
    if phone is not None:
        updates["phone"] = _phone(phone)
    if notes is not None:
        updates["notes"] = v.text("Notes", notes, max_len=500, required=False)
    with transaction(conn):
        before = require(repo.get_supplier(conn, supplier_id), "Supplier", supplier_id)
        diff = changed_fields(before, updates)
        if not diff:
            return {}
        if "name" in diff:
            other = repo.find_supplier_by_name(conn, diff["name"])
            if other and other["id"] != supplier_id:
                raise DuplicateError("Supplier name", f"'{diff['name']}' already exists")
        repo.update_supplier(conn, supplier_id, diff)
        audit.record(conn, "supplier", supplier_id, "UPDATE", {k: before[k] for k in diff}, diff)
    return diff


def set_supplier_active(conn, supplier_id: int, active: bool, reason: str = "") -> bool:
    reason = v.text("Reason", reason, max_len=300, required=not active)
    with transaction(conn):
        before = require(repo.get_supplier(conn, supplier_id), "Supplier", supplier_id)
        if bool(before["is_active"]) == active:
            return False
        repo.update_supplier(conn, supplier_id, {"is_active": int(active)})
        audit.record(conn, "supplier", supplier_id, "STATUS", {"is_active": before["is_active"]},
                     {"is_active": int(active)}, reason or "Reactivated")
    return True


def delete_supplier(conn, supplier_id: int, confirm_name: str) -> None:
    """Permanent deletion only for a supplier with no offers and no purchases; else deactivate."""
    with transaction(conn):
        sup = require(repo.get_supplier(conn, supplier_id), "Supplier", supplier_id)
        confirm_matches(sup["name"], confirm_name, "supplier name")
        deps = repo.supplier_dependant_counts(conn, supplier_id)
        if deps:
            raise HistoryExistsError(
                f"'{sup['name']}' has {deps.get('supplier_offer', 0)} price-list entries and "
                f"{deps.get('purchase', 0)} purchases. Deactivate the supplier instead; history is kept.", deps)
        repo.delete_supplier(conn, supplier_id)
        audit.record(conn, "supplier", supplier_id, "DELETE", before={k: sup[k] for k in ("name", "phone", "notes")})


def list_suppliers(conn, include_inactive: bool = True) -> list[dict[str, Any]]:
    return repo.list_suppliers(conn, include_inactive)


def get_supplier(conn, supplier_id: int) -> dict[str, Any]:
    return require(repo.get_supplier(conn, supplier_id), "Supplier", supplier_id)


# ---------------------------------------------------------------- offers
def _clean_offer(fields: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "unit_cost_paise" in fields:
        out["unit_cost_paise"] = v.integer("Estimated unit price (paise)", fields["unit_cost_paise"],
                                           minimum=0, maximum=MAX_UNIT_COST_PAISE)
    if "gst_rate_bp" in fields:
        out["gst_rate_bp"] = v.integer("GST rate (basis points)", fields["gst_rate_bp"], minimum=0, maximum=10000)
    if "pack_size" in fields:
        out["pack_size"] = v.integer("Pack size", fields["pack_size"], minimum=1, maximum=MAX_PACK)
    if "min_order_packs" in fields:
        out["min_order_packs"] = v.integer("Minimum order (packs)", fields["min_order_packs"], minimum=1, maximum=MAX_PACK)
    if "lead_time_days" in fields:
        out["lead_time_days"] = v.integer("Lead time (days)", fields["lead_time_days"], minimum=0, maximum=MAX_LEAD_DAYS)
    for flag in ("is_available", "is_preferred", "price_includes_gst"):
        if flag in fields:
            if fields[flag] not in (True, False, 0, 1):
                raise ValidationError(flag, "must be yes or no")
            out[flag] = int(bool(fields[flag]))
    return out


def add_offer(conn, variant_id: int, supplier_id: int, unit_cost_paise: int, gst_rate_bp: int = 0,
              pack_size: int = 1, min_order_packs: int = 1, lead_time_days: int = 0,
              is_available: bool = True, is_preferred: bool = False, price_includes_gst: bool = False) -> int:
    """unit_cost_paise is the supplier's price per unit; price_includes_gst says whether it already
    contains GST (True) or GST is added on top (False, default)."""
    clean = _clean_offer(dict(unit_cost_paise=unit_cost_paise, gst_rate_bp=gst_rate_bp, pack_size=pack_size,
                              min_order_packs=min_order_packs, lead_time_days=lead_time_days,
                              is_available=is_available, is_preferred=is_preferred,
                              price_includes_gst=price_includes_gst))
    with transaction(conn):
        variant = require(cat_repo.get_variant(conn, variant_id), "Variant", variant_id)
        supplier = require(repo.get_supplier(conn, supplier_id), "Supplier", supplier_id)
        if variant["status"] == "DISCONTINUED":
            raise ValidationError("Variant", f"{variant['sku']} is discontinued; reactivate it before adding prices")
        if not supplier["is_active"]:
            raise ValidationError("Supplier", f"'{supplier['name']}' is inactive; reactivate it first")
        if repo.find_offer(conn, variant_id, supplier_id):
            raise DuplicateError("Supplier", f"'{supplier['name']}' already has a price for {variant['sku']}; edit it instead")
        if clean["is_preferred"]:
            repo.clear_preferred(conn, variant_id)
        with friendly_integrity_errors("Supplier", "this supplier already has a price for this variant"):
            oid = repo.insert_offer(conn, variant_id, supplier_id, **clean)
        audit.record(conn, "supplier_offer", oid, "CREATE",
                     after={**clean, "variant_id": variant_id, "supplier_id": supplier_id})
    return oid


def update_offer(conn, offer_id: int, **fields: Any) -> dict[str, Any]:
    clean = _clean_offer(fields)
    with transaction(conn):
        before = require(repo.get_offer(conn, offer_id), "Price-list entry", offer_id)
        diff = changed_fields(before, clean)
        if not diff:
            return {}
        if diff.get("is_preferred") == 1:
            repo.clear_preferred(conn, before["variant_id"])
        repo.update_offer(conn, offer_id, diff)
        audit.record(conn, "supplier_offer", offer_id, "UPDATE", {k: before[k] for k in diff}, diff)
    return diff


def set_preferred(conn, offer_id: int) -> None:
    update_offer(conn, offer_id, is_preferred=True)


def remove_offer(conn, offer_id: int) -> None:
    """Remove a price-list entry; refused if past recommendations refer to it (mark unavailable instead)."""
    with transaction(conn):
        offer = require(repo.get_offer(conn, offer_id), "Price-list entry", offer_id)
        deps = repo.offer_dependant_counts(conn, offer_id)
        if deps:
            raise HistoryExistsError("Past recommendations refer to this price; mark it unavailable instead.", deps)
        repo.delete_offer(conn, offer_id)
        audit.record(conn, "supplier_offer", offer_id, "DELETE",
                     before={k: offer[k] for k in ("variant_id", "supplier_id", "unit_cost_paise", "gst_rate_bp",
                                                   "pack_size", "min_order_packs")})


def offers_for_variant(conn, variant_id: int) -> list[dict[str, Any]]:
    return repo.offers_for_variant(conn, variant_id)


def offers_for_supplier(conn, supplier_id: int) -> list[dict[str, Any]]:
    return repo.offers_for_supplier(conn, supplier_id)


def pack_rule_warnings(offer: dict[str, Any], quantity: int) -> list[str]:
    """Explain how a quantity fits the supplier's pack-size and minimum-order rules."""
    warnings = []
    pack, min_packs = offer["pack_size"], offer["min_order_packs"]
    if quantity % pack:
        warnings.append(f"{quantity} is not a whole number of packs of {pack} "
                        f"(nearest: {quantity // pack * pack} or {(quantity // pack + 1) * pack}).")
    if quantity < pack * min_packs:
        warnings.append(f"Below the minimum order of {min_packs} pack(s) = {pack * min_packs} units.")
    return warnings
