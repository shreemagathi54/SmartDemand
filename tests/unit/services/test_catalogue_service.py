"""Catalogue workflows, validation, duplicates, history preservation and audit."""

import pytest

from smartshop.core.errors import (ConfirmationError, DuplicateError, HistoryExistsError, NotFoundError,
                                   ValidationError)
from smartshop.services import catalogue_service as cat
from smartshop.services import inventory_service as inv
from smartshop.services import purchase_service as pur
from smartshop.services import supplier_service as sup
from tests.unit.services.conftest import audit_actions, count


# ---------------------------------------------------------------- normal workflow
def test_create_and_view_catalogue(conn, shop):
    [row] = cat.search_variants(conn, "blue")
    assert row["sku"] == "GP-BLU-05"                     # normalised to upper case
    assert row["product_name"] == "Gel pen" and row["category_name"] == "Pens"
    assert row["status"] == "ACTIVE" and row["safety_stock"] == 20
    assert row["best_supplier"] == "Erode Wholesale" and row["best_pack_size"] == 10
    assert row["est_unit_cost_paise"] == 850 and row["est_unit_cost_incl_gst_paise"] == 1003
    assert row["stock_qty"] == 0


@pytest.mark.parametrize("query, expected", [
    ("GEL", 2), ("blk", 1), ("pens", 2), ("0.5", 2), ("nothing-like-this", 0), ("%", 0), ("_", 0),
])
def test_search_partial_case_insensitive_and_wildcard_safe(conn, shop, query, expected):
    assert len(cat.search_variants(conn, query)) == expected


def test_search_by_category_and_status(conn, shop):
    cat.set_variant_status(conn, shop["black"], "PAUSED", "Supplier strike")
    assert [r["sku"] for r in cat.search_variants(conn, statuses={"PAUSED"})] == ["GP-BLK-05"]
    other = cat.create_category(conn, "Paper")
    assert cat.search_variants(conn, category_id=other) == []


def test_variant_with_opening_stock(conn, shop):
    vid = cat.create_variant(conn, shop["gel"], "GP-RED-05", "Red 0.5 mm", 0.01, opening_stock=40,
                             opening_date="2026-01-01")
    assert inv.current_stock(conn, vid) == 40
    assert audit_actions(conn, "stock_movement") == ["CREATE"]


def test_edit_variant_records_only_changed_fields(conn, shop):
    diff = cat.update_variant(conn, shop["blue"], safety_stock=30, label="Blue 0.5 mm")
    assert diff == {"safety_stock": 30}
    event = conn.execute("SELECT before_json, after_json FROM audit_log WHERE entity='variant' "
                         "AND action='UPDATE'").fetchone()
    assert (event[0], event[1]) == ('{"safety_stock": 20}', '{"safety_stock": 30}')


def test_edit_with_no_changes_writes_no_audit(conn, shop):
    before = count(conn, "audit_log")
    assert cat.update_variant(conn, shop["blue"], safety_stock=20) == {}
    assert count(conn, "audit_log") == before


def test_three_availability_states_with_labels(conn, shop):
    from smartshop.core.statuses import variant_status_label
    for code, label in [("PAUSED", "Temporarily Unavailable"), ("DISCONTINUED", "Discontinued"), ("ACTIVE", "Active")]:
        assert cat.set_variant_status(conn, shop["blue"], code, "testing states")
        assert variant_status_label(cat.get_variant(conn, shop["blue"])["status"]) == label
    assert audit_actions(conn, "variant", shop["blue"])[-3:] == ["STATUS"] * 3


def test_status_change_needs_reason_except_reactivation(conn, shop):
    with pytest.raises(ValidationError, match="Reason"):
        cat.set_variant_status(conn, shop["blue"], "DISCONTINUED", "")
    cat.set_variant_status(conn, shop["blue"], "PAUSED", "monsoon")
    assert cat.set_variant_status(conn, shop["blue"], "ACTIVE") is True
    assert cat.set_variant_status(conn, shop["blue"], "ACTIVE") is False   # no-op


def test_status_cannot_be_changed_through_edit(conn, shop):
    with pytest.raises(ValidationError, match="set_variant_status"):
        cat.update_variant(conn, shop["blue"], status="DISCONTINUED")


# ---------------------------------------------------------------- invalid input
@pytest.mark.parametrize("kwargs, field", [
    (dict(sku="", label="X", storage_litres_per_unit=0.1), "SKU"),
    (dict(sku="A-1", label="   ", storage_litres_per_unit=0.1), "Variant"),
    (dict(sku="A-1", label="X", storage_litres_per_unit=0), "Storage"),
    (dict(sku="A-1", label="X", storage_litres_per_unit=-2), "Storage"),
    (dict(sku="A-1", label="X", storage_litres_per_unit="big"), "Storage"),
    (dict(sku="A-1", label="X", storage_litres_per_unit=0.1, safety_stock=-1), "Safety stock"),
    (dict(sku="A-1", label="X", storage_litres_per_unit=0.1, safety_stock="ten"), "Safety stock"),
    (dict(sku="A-1", label="X", storage_litres_per_unit=0.1, opening_stock=-5), "Opening stock"),
    (dict(sku="A-1", label="X", storage_litres_per_unit=0.1, status="SOLD"), "Status"),
    (dict(sku="A 1#", label="X", storage_litres_per_unit=0.1), "SKU"),
])
def test_invalid_variant_inputs_rejected_with_field_names(conn, shop, kwargs, field):
    before = count(conn, "variant")
    with pytest.raises(ValidationError) as exc:
        cat.create_variant(conn, shop["gel"], **kwargs)
    assert exc.value.field.startswith(field)
    assert count(conn, "variant") == before


def test_blank_category_and_product_names(conn, shop):
    with pytest.raises(ValidationError, match="Category name: cannot be blank"):
        cat.create_category(conn, "  ")
    with pytest.raises(ValidationError, match="Product name: cannot be blank"):
        cat.create_product(conn, shop["pens"], "")


def test_missing_relationships(conn, shop):
    with pytest.raises(NotFoundError, match="Category 999"):
        cat.create_product(conn, 999, "Ghost")
    with pytest.raises(NotFoundError, match="Product 999"):
        cat.create_variant(conn, 999, "X-1", "X", 0.1)
    with pytest.raises(NotFoundError):
        cat.update_variant(conn, shop["blue"], product_id=999)


# ---------------------------------------------------------------- duplicates / double submission
def test_duplicate_submissions_do_not_create_second_records(conn, shop):
    for call in (lambda: cat.create_category(conn, "pens"),
                 lambda: cat.create_product(conn, shop["pens"], "GEL PEN"),
                 lambda: cat.create_variant(conn, shop["gel"], "GP-BLU-05", "Something else", 0.1),
                 lambda: cat.create_variant(conn, shop["gel"], "NEW-SKU", "blue 0.5 mm", 0.1)):
        with pytest.raises(DuplicateError):
            call()
    assert (count(conn, "category"), count(conn, "product"), count(conn, "variant")) == (1, 1, 2)


def test_edit_into_duplicate_rejected(conn, shop):
    with pytest.raises(DuplicateError, match="SKU"):
        cat.update_variant(conn, shop["black"], sku="gp-blu-05")
    with pytest.raises(DuplicateError, match="Variant"):
        cat.update_variant(conn, shop["black"], label="BLUE 0.5 MM")


# ---------------------------------------------------------------- removal and history
def test_delete_variant_without_history_requires_typed_confirmation(conn, shop):
    with pytest.raises(ConfirmationError):
        cat.delete_variant(conn, shop["blue"], confirm_sku="wrong")
    assert count(conn, "variant") == 2
    cat.delete_variant(conn, shop["blue"], confirm_sku="gp-blu-05")      # case-insensitive
    assert count(conn, "variant") == 1
    assert count(conn, "supplier_offer") == 0                             # its price went with it
    assert "DELETE" in audit_actions(conn, "variant", shop["blue"])
    assert "DELETE" in audit_actions(conn, "supplier_offer", shop["offer_blue_erode"])


def test_variant_with_sales_or_purchases_cannot_be_deleted_only_discontinued(conn, shop):
    conn.execute("INSERT INTO sales_transaction (variant_id, sale_date, quantity) VALUES (?, '2026-05-02', 3)",
                 (shop["blue"],))
    pur.create_purchase(conn, shop["erode"], "2026-05-01",
                        [{"variant_id": shop["blue"], "quantity": 20, "actual_unit_cost_paise": 820, "gst_rate_bp": 1800}])
    with pytest.raises(HistoryExistsError) as exc:
        cat.delete_variant(conn, shop["blue"], confirm_sku="GP-BLU-05")
    assert exc.value.dependants == {"sales_transaction": 1, "purchase_line": 1}
    assert "Discontinued instead" in str(exc.value)
    cat.set_variant_status(conn, shop["blue"], "DISCONTINUED", "No longer stocked")
    # history fully preserved
    assert count(conn, "sales_transaction") == 1
    assert pur.actual_cost_history(conn, shop["blue"])[0]["actual_unit_cost_paise"] == 820
    assert cat.search_variants(conn, "blue", statuses={"DISCONTINUED"})[0]["sku"] == "GP-BLU-05"


def test_discontinue_product_archives_all_variants_keeps_history(conn, shop):
    inv.record_opening_stock(conn, shop["blue"], 15, "2026-01-01")
    assert cat.discontinue_product(conn, shop["gel"], "Brand withdrawn") == 2
    statuses = {r["status"] for r in cat.search_variants(conn, "gel")}
    assert statuses == {"DISCONTINUED"}
    assert inv.current_stock(conn, shop["blue"]) == 15
    assert cat.list_products(conn)[0]["live_variant_count"] == 0


def test_delete_product_refused_when_any_variant_has_history(conn, shop):
    inv.record_opening_stock(conn, shop["black"], 5, "2026-01-01")
    with pytest.raises(HistoryExistsError, match="Discontinue it instead"):
        cat.delete_product(conn, shop["gel"], confirm_name="Gel pen")
    assert count(conn, "product") == 1 and count(conn, "variant") == 2


def test_delete_product_without_history(conn, shop):
    with pytest.raises(ConfirmationError):
        cat.delete_product(conn, shop["gel"], confirm_name="")
    cat.delete_product(conn, shop["gel"], confirm_name="gel pen")
    assert (count(conn, "product"), count(conn, "variant"), count(conn, "supplier_offer")) == (0, 0, 0)


def test_delete_category_only_when_empty(conn, shop):
    with pytest.raises(HistoryExistsError, match="still has 1 product"):
        cat.delete_category(conn, shop["pens"], confirm_name="Pens")
    empty = cat.create_category(conn, "Art supplies")
    cat.delete_category(conn, empty, confirm_name="art supplies")
    assert [c["name"] for c in cat.list_categories(conn)] == ["Pens"]


def test_failed_operation_leaves_no_partial_changes(conn, shop):
    """Deleting a product: if one variant has history, none of its variants is deleted."""
    inv.record_opening_stock(conn, shop["black"], 5, "2026-01-01")   # black has history, blue does not
    audit_before = count(conn, "audit_log")
    with pytest.raises(HistoryExistsError):
        cat.delete_product(conn, shop["gel"], confirm_name="Gel pen")
    assert count(conn, "variant") == 2 and count(conn, "supplier_offer") == 1
    assert count(conn, "audit_log") == audit_before


def test_every_change_is_audited(conn, shop):
    assert audit_actions(conn, "category") == ["CREATE"]
    assert audit_actions(conn, "product") == ["CREATE"]
    assert audit_actions(conn, "variant") == ["CREATE", "CREATE"]
    cat.update_product(conn, shop["gel"], description="Smooth gel ink")
    cat.rename_category(conn, shop["pens"], "Pens & Refills")
    assert audit_actions(conn, "product") == ["CREATE", "UPDATE"]
    assert audit_actions(conn, "category") == ["CREATE", "UPDATE"]
