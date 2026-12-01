"""Catalogue use cases: categories, products, variants.

Rules:
* Inputs are validated with field-specific messages before touching the database.
* Every change runs in one transaction together with its audit record.
* History is never destroyed: a variant with sales, stock, purchases, forecasts or
  recommendations can only be discontinued, not deleted (DECISION_LOG D-031).
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from smartshop.core import validation as v
from smartshop.core.errors import DuplicateError, HistoryExistsError, ValidationError
from smartshop.core.statuses import VARIANT_STATUSES, variant_status_label
from smartshop.db.connection import transaction
from smartshop.db.repositories import audit
from smartshop.db.repositories import catalogue as repo
from smartshop.db.repositories import inventory as inv_repo
from smartshop.db.repositories import suppliers as sup_repo
from smartshop.services._common import changed_fields, confirm_matches, friendly_integrity_errors, require

MAX_STORAGE_LITRES = 1000.0
MAX_SAFETY_STOCK = 1_000_000


# ---------------------------------------------------------------- categories
def create_category(conn: sqlite3.Connection, name: str) -> int:
    name = v.text("Category name", name, max_len=60)
    with transaction(conn):
        if repo.find_category_by_name(conn, name):
            raise DuplicateError("Category name", f"'{name}' already exists")
        with friendly_integrity_errors("Category name", f"'{name}' already exists"):
            cid = repo.insert_category(conn, name)
        audit.record(conn, "category", cid, "CREATE", after={"name": name})
    return cid


def rename_category(conn, category_id: int, name: str) -> None:
    name = v.text("Category name", name, max_len=60)
    with transaction(conn):
        before = require(repo.get_category(conn, category_id), "Category", category_id)
        other = repo.find_category_by_name(conn, name)
        if other and other["id"] != category_id:
            raise DuplicateError("Category name", f"'{name}' already exists")
        repo.rename_category(conn, category_id, name)
        audit.record(conn, "category", category_id, "UPDATE", {"name": before["name"]}, {"name": name})


def delete_category(conn, category_id: int, confirm_name: str) -> None:
    with transaction(conn):
        cat = require(repo.get_category(conn, category_id), "Category", category_id)
        confirm_matches(cat["name"], confirm_name, "category name")
        n = repo.category_product_count(conn, category_id)
        if n:
            raise HistoryExistsError(f"Category '{cat['name']}' still has {n} product(s); move or remove them first.",
                                     {"product": n})
        repo.delete_category(conn, category_id)
        audit.record(conn, "category", category_id, "DELETE", before={"name": cat["name"]})


def list_categories(conn) -> list[dict[str, Any]]:
    return repo.list_categories(conn)


# ---------------------------------------------------------------- products
def create_product(conn, category_id: int, name: str, description: str = "") -> int:
    name = v.text("Product name", name, max_len=80)
    description = v.text("Description", description, max_len=500, required=False)
    with transaction(conn):
        require(repo.get_category(conn, category_id), "Category", category_id)
        if repo.find_product(conn, category_id, name):
            raise DuplicateError("Product name", f"'{name}' already exists in this category")
        with friendly_integrity_errors("Product name", f"'{name}' already exists in this category"):
            pid = repo.insert_product(conn, category_id, name, description)
        audit.record(conn, "product", pid, "CREATE",
                     after={"category_id": category_id, "name": name, "description": description})
    return pid


def update_product(conn, product_id: int, *, name: str | None = None, description: str | None = None,
                   category_id: int | None = None) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if name is not None:
        updates["name"] = v.text("Product name", name, max_len=80)
    if description is not None:
        updates["description"] = v.text("Description", description, max_len=500, required=False)
    if category_id is not None:
        updates["category_id"] = category_id
    with transaction(conn):
        before = require(repo.get_product(conn, product_id), "Product", product_id)
        if "category_id" in updates:
            require(repo.get_category(conn, updates["category_id"]), "Category", updates["category_id"])
        diff = changed_fields(before, updates)
        if not diff:
            return {}
        target_cat = diff.get("category_id", before["category_id"])
        target_name = diff.get("name", before["name"])
        other = repo.find_product(conn, target_cat, target_name)
        if other and other["id"] != product_id:
            raise DuplicateError("Product name", f"'{target_name}' already exists in that category")
        repo.update_product(conn, product_id, diff)
        audit.record(conn, "product", product_id, "UPDATE", {k: before[k] for k in diff}, diff)
    return diff


def list_products(conn) -> list[dict[str, Any]]:
    return repo.list_products(conn)


def discontinue_product(conn, product_id: int, reason: str) -> int:
    """Archive a product safely: every variant becomes DISCONTINUED; all history is kept."""
    reason = v.text("Reason", reason, max_len=300)
    changed = 0
    with transaction(conn):
        require(repo.get_product(conn, product_id), "Product", product_id)
        for vid in repo.variant_ids_for_product(conn, product_id):
            variant = repo.get_variant(conn, vid)
            if variant["status"] != "DISCONTINUED":
                set_variant_status(conn, vid, "DISCONTINUED", reason)
                changed += 1
    return changed


def delete_product(conn, product_id: int, confirm_name: str) -> None:
    """Permanent deletion — only when none of its variants has any history."""
    with transaction(conn):
        product = require(repo.get_product(conn, product_id), "Product", product_id)
        confirm_matches(product["name"], confirm_name, "product name")
        history: dict[str, int] = {}
        for vid in repo.variant_ids_for_product(conn, product_id):
            for table, n in repo.variant_history_counts(conn, vid).items():
                history[table] = history.get(table, 0) + n
        if history:
            raise HistoryExistsError(
                f"'{product['name']}' has history ({_describe(history)}); it cannot be deleted. "
                "Discontinue it instead — its records stay available for reports.", history)
        for vid in repo.variant_ids_for_product(conn, product_id):
            _delete_variant_rows(conn, vid)
        repo.delete_product(conn, product_id)
        audit.record(conn, "product", product_id, "DELETE",
                     before={"name": product["name"], "category_id": product["category_id"]})


# ---------------------------------------------------------------- variants
def _clean_variant_fields(fields: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "sku" in fields:
        out["sku"] = v.sku("SKU", fields["sku"])
    if "label" in fields:
        out["label"] = v.text("Variant", fields["label"], max_len=80)
    if "unit" in fields:
        out["unit"] = v.text("Unit", fields["unit"], max_len=20)
    if "storage_litres_per_unit" in fields:
        out["storage_litres_per_unit"] = v.positive_number(
            "Storage per unit (litres)", fields["storage_litres_per_unit"], maximum=MAX_STORAGE_LITRES)
    if "safety_stock" in fields:
        out["safety_stock"] = v.integer("Safety stock", fields["safety_stock"], minimum=0, maximum=MAX_SAFETY_STOCK)
    if "product_id" in fields:
        out["product_id"] = v.integer("Product", fields["product_id"], minimum=1)
    return out


def create_variant(conn, product_id: int, sku: str, label: str, storage_litres_per_unit: float,
                   safety_stock: int = 0, unit: str = "piece", status: str = "ACTIVE",
                   opening_stock: int = 0, opening_date: str | date | None = None) -> int:
    clean = _clean_variant_fields({"sku": sku, "label": label, "unit": unit,
                                   "storage_litres_per_unit": storage_litres_per_unit, "safety_stock": safety_stock})
    status = v.choice("Status", status, VARIANT_STATUSES)
    opening_stock = v.integer("Opening stock", opening_stock, minimum=0)
    opening_day = v.iso_date("Opening stock date", opening_date or date.today())
    with transaction(conn):
        require(repo.get_product(conn, product_id), "Product", product_id)
        if repo.find_variant_by_sku(conn, clean["sku"]):
            raise DuplicateError("SKU", f"'{clean['sku']}' is already used by another variant")
        if repo.find_variant_by_label(conn, product_id, clean["label"]):
            raise DuplicateError("Variant", f"'{clean['label']}' already exists for this product")
        with friendly_integrity_errors("SKU", f"'{clean['sku']}' is already used"):
            vid = repo.insert_variant(conn, product_id, clean["sku"], clean["label"], clean["unit"],
                                      clean["storage_litres_per_unit"], clean["safety_stock"], status)
        audit.record(conn, "variant", vid, "CREATE", after={**clean, "product_id": product_id, "status": status})
        if opening_stock:
            mid = inv_repo.insert_movement(conn, vid, opening_day, opening_stock, "OPENING", reason="Opening stock")
            audit.record(conn, "stock_movement", mid, "CREATE",
                         after={"variant_id": vid, "kind": "OPENING", "qty_change": opening_stock, "date": opening_day})
    return vid


def update_variant(conn, variant_id: int, **fields: Any) -> dict[str, Any]:
    """Edit details. Status has its own function (it needs a reason)."""
    if "status" in fields:
        raise ValidationError("Status", "use set_variant_status() so the reason is recorded")
    clean = _clean_variant_fields(fields)
    with transaction(conn):
        before = require(repo.get_variant(conn, variant_id), "Variant", variant_id)
        diff = changed_fields(before, clean)
        if not diff:
            return {}
        if "sku" in diff:
            other = repo.find_variant_by_sku(conn, diff["sku"])
            if other and other["id"] != variant_id:
                raise DuplicateError("SKU", f"'{diff['sku']}' is already used by another variant")
        if "product_id" in diff:
            require(repo.get_product(conn, diff["product_id"]), "Product", diff["product_id"])
        target_product = diff.get("product_id", before["product_id"])
        target_label = diff.get("label", before["label"])
        other = repo.find_variant_by_label(conn, target_product, target_label)
        if other and other["id"] != variant_id:
            raise DuplicateError("Variant", f"'{target_label}' already exists for that product")
        repo.update_variant(conn, variant_id, diff)
        audit.record(conn, "variant", variant_id, "UPDATE", {k: before[k] for k in diff}, diff)
    return diff


def set_variant_status(conn, variant_id: int, status: str, reason: str = "") -> bool:
    """Active / Temporarily Unavailable / Discontinued. Returns False if nothing changed."""
    status = v.choice("Status", status, VARIANT_STATUSES)
    reason = v.text("Reason", reason, max_len=300, required=status != "ACTIVE")
    with transaction(conn):
        before = require(repo.get_variant(conn, variant_id), "Variant", variant_id)
        if before["status"] == status:
            return False
        repo.update_variant(conn, variant_id, {"status": status})
        audit.record(conn, "variant", variant_id, "STATUS",
                     {"status": before["status"]}, {"status": status},
                     reason or f"Set to {variant_status_label(status)}")
    return True


def delete_variant(conn, variant_id: int, confirm_sku: str) -> None:
    """Permanent deletion of a variant with no history (its price-list offers go with it)."""
    with transaction(conn):
        variant = require(repo.get_variant(conn, variant_id), "Variant", variant_id)
        confirm_matches(variant["sku"], confirm_sku, "SKU")
        history = repo.variant_history_counts(conn, variant_id)
        if history:
            raise HistoryExistsError(
                f"{variant['sku']} has history ({_describe(history)}); it cannot be deleted. "
                "Mark it Discontinued instead — sales and cost records are preserved.", history)
        _delete_variant_rows(conn, variant_id)


def _delete_variant_rows(conn, variant_id: int) -> None:
    variant = repo.get_variant(conn, variant_id)
    for offer in sup_repo.delete_offers_for_variant(conn, variant_id):
        audit.record(conn, "supplier_offer", offer["id"], "DELETE", before=offer, reason="variant deleted")
    repo.delete_variant(conn, variant_id)
    audit.record(conn, "variant", variant_id, "DELETE",
                 before={k: variant[k] for k in ("sku", "label", "product_id", "status")})


def get_variant(conn, variant_id: int) -> dict[str, Any]:
    return require(repo.get_variant(conn, variant_id), "Variant", variant_id)


def search_variants(conn, text: str = "", category_id: int | None = None,
                    statuses: set[str] | frozenset[str] | None = None) -> list[dict[str, Any]]:
    if statuses:
        statuses = frozenset(v.choice("Status", s, VARIANT_STATUSES) for s in statuses)
    return repo.search_variants(conn, text=text, category_id=category_id, statuses=statuses or None)


def history_summary(conn, variant_id: int) -> dict[str, int]:
    return repo.variant_history_counts(conn, variant_id)


def _describe(counts: dict[str, int]) -> str:
    names = {"sales_transaction": "sales", "monthly_sales_total": "monthly sales totals",
             "stock_movement": "stock movements", "stock_count": "stock counts", "purchase_line": "purchases",
             "forecast_evaluation": "forecast evaluations", "forecast_result": "forecasts",
             "recommendation_line": "recommendations"}
    return ", ".join(f"{n} {names.get(t, t)}" for t, n in sorted(counts.items()))
