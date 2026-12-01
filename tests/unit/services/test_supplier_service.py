"""Suppliers and price-list entries: availability, pack rules, duplicates, history."""

import pytest

from smartshop.core.errors import ConfirmationError, DuplicateError, HistoryExistsError, ValidationError
from smartshop.services import catalogue_service as cat
from smartshop.services import purchase_service as pur
from smartshop.services import supplier_service as sup
from tests.unit.services.conftest import audit_actions, count


def test_supplier_crud_and_audit(conn, shop):
    sup.update_supplier(conn, shop["salem"], phone="+91 427 245 0000", notes="Closed Sundays")
    assert sup.get_supplier(conn, shop["salem"])["phone"] == "+91 427 245 0000"
    assert audit_actions(conn, "supplier", shop["salem"]) == ["CREATE", "UPDATE"]


@pytest.mark.parametrize("name, phone", [("", ""), ("Valid Name", "call me")])
def test_supplier_validation(conn, name, phone):
    with pytest.raises(ValidationError):
        sup.create_supplier(conn, name, phone)


def test_duplicate_supplier_rejected_case_insensitive(conn, shop):
    with pytest.raises(DuplicateError):
        sup.create_supplier(conn, "erode wholesale")
    assert count(conn, "supplier") == 2


@pytest.mark.parametrize("field, value", [
    ("unit_cost_paise", -1), ("unit_cost_paise", "8.50"), ("pack_size", 0), ("pack_size", -10),
    ("min_order_packs", 0), ("gst_rate_bp", 10001), ("gst_rate_bp", -1), ("lead_time_days", -2),
    ("lead_time_days", 400), ("is_available", "maybe"),
])
def test_invalid_offer_values(conn, shop, field, value):
    kwargs = dict(unit_cost_paise=900, pack_size=12, min_order_packs=1)
    kwargs[field] = value
    with pytest.raises(ValidationError) as err:
        sup.add_offer(conn, shop["black"], shop["erode"], **kwargs)
    expected_field = {"unit_cost_paise": "Estimated unit price (paise)", "pack_size": "Pack size",
                      "min_order_packs": "Minimum order (packs)", "gst_rate_bp": "GST rate (basis points)",
                      "lead_time_days": "Lead time (days)", "is_available": "is_available"}[field]
    assert err.value.field == expected_field, "the message names the field that is wrong"
    assert count(conn, "supplier_offer") == 1


def test_one_price_per_supplier_per_variant(conn, shop):
    with pytest.raises(DuplicateError, match="edit it instead"):
        sup.add_offer(conn, shop["blue"], shop["erode"], unit_cost_paise=800)


def test_preferred_supplier_is_exclusive(conn, shop):
    salem_offer = sup.add_offer(conn, shop["blue"], shop["salem"], unit_cost_paise=900, is_preferred=True)
    sup.set_preferred(conn, shop["offer_blue_erode"])
    prefs = {o["supplier_name"]: o["is_preferred"] for o in sup.offers_for_variant(conn, shop["blue"])}
    assert prefs == {"Erode Wholesale": 1, "Salem Stationers": 0}
    assert salem_offer


def test_best_offer_respects_availability_and_supplier_status(conn, shop):
    sup.add_offer(conn, shop["blue"], shop["salem"], unit_cost_paise=800, gst_rate_bp=1800)  # cheaper
    assert cat.search_variants(conn, "blue")[0]["best_supplier"] == "Salem Stationers"
    salem_offer = [o for o in sup.offers_for_variant(conn, shop["blue"]) if o["supplier_name"] == "Salem Stationers"][0]
    sup.update_offer(conn, salem_offer["id"], is_available=False)        # supplier out of stock
    assert cat.search_variants(conn, "blue")[0]["best_supplier"] == "Erode Wholesale"
    sup.set_supplier_active(conn, shop["erode"], False, "Closed for renovation")
    row = cat.search_variants(conn, "blue")[0]
    assert row["best_supplier"] is None and row["usable_offer_count"] == 0
    usable = {o["supplier_name"]: o["is_usable"] for o in sup.offers_for_variant(conn, shop["blue"])}
    assert usable == {"Erode Wholesale": 0, "Salem Stationers": 0}


def test_cannot_add_price_for_discontinued_variant_or_inactive_supplier(conn, shop):
    cat.set_variant_status(conn, shop["black"], "DISCONTINUED", "dropped")
    with pytest.raises(ValidationError, match="discontinued"):
        sup.add_offer(conn, shop["black"], shop["salem"], unit_cost_paise=100)
    sup.set_supplier_active(conn, shop["salem"], False, "stopped")
    with pytest.raises(ValidationError, match="inactive"):
        sup.add_offer(conn, shop["blue"], shop["salem"], unit_cost_paise=100)


def test_deactivation_requires_reason(conn, shop):
    with pytest.raises(ValidationError, match="Reason"):
        sup.set_supplier_active(conn, shop["salem"], False, "")


def test_pack_rule_warnings():
    offer = {"pack_size": 10, "min_order_packs": 2}
    assert sup.pack_rule_warnings(offer, 40) == []
    w = sup.pack_rule_warnings(offer, 15)
    assert "not a whole number of packs of 10 (nearest: 10 or 20)" in w[0]
    assert "minimum order of 2 pack(s) = 20 units" in w[1]


def test_supplier_with_history_cannot_be_deleted(conn, shop):
    with pytest.raises(HistoryExistsError, match="Deactivate the supplier instead"):
        sup.delete_supplier(conn, shop["erode"], confirm_name="Erode Wholesale")
    with pytest.raises(ConfirmationError):
        sup.delete_supplier(conn, shop["salem"], confirm_name="Salem")
    sup.delete_supplier(conn, shop["salem"], confirm_name="salem stationers")
    assert count(conn, "supplier") == 1


def test_remove_offer_and_estimate_independent_of_actual_cost(conn, shop):
    p = pur.create_purchase(conn, shop["erode"], "2026-06-01",
                            [{"variant_id": shop["blue"], "quantity": 20, "actual_unit_cost_paise": 820, "gst_rate_bp": 1800}])
    sup.update_offer(conn, shop["offer_blue_erode"], unit_cost_paise=990)   # price list rises
    assert cat.search_variants(conn, "blue")[0]["est_unit_cost_paise"] == 990
    assert pur.actual_cost_history(conn, shop["blue"])[0]["actual_unit_cost_paise"] == 820
    sup.remove_offer(conn, shop["offer_blue_erode"])                         # removing the estimate…
    assert pur.actual_cost_history(conn, shop["blue"])[0]["actual_unit_cost_paise"] == 820   # …keeps actuals
    assert p.purchase_id


def test_money_round_trip_through_the_database(conn, shop):
    """ACCEPTANCE P3 (Phase 10): ₹0.10 + ₹0.20 stored and summed in SQLite = exactly 30 paise."""
    from smartshop.core.money import format_inr, parse_rupees
    a = sup.add_offer(conn, shop["black"], shop["erode"], unit_cost_paise=parse_rupees("Price", "0.10"))
    b = sup.add_offer(conn, shop["black"], shop["salem"], unit_cost_paise=parse_rupees("Price", "₹0.20"))
    total = conn.execute("SELECT SUM(unit_cost_paise), typeof(SUM(unit_cost_paise)) FROM supplier_offer "
                         "WHERE id IN (?, ?)", (a, b)).fetchone()
    assert tuple(total) == (30, "integer") and format_inr(total[0]) == "₹0.30"
