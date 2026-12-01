"""Purchases: actual cost history, receiving adds stock once, duplicate submissions, settings."""

import pytest

from smartshop.core.errors import NotFoundError, ValidationError
from smartshop.services import catalogue_service as cat
from smartshop.services import inventory_service as inv
from smartshop.services import purchase_service as pur
from smartshop.services import settings_service as settings
from smartshop.services import supplier_service as sup
from tests.unit.services.conftest import audit_actions, count


def _line(variant, qty=20, cost=820, gst=1800):
    return {"variant_id": variant, "quantity": qty, "actual_unit_cost_paise": cost, "gst_rate_bp": gst}


def test_order_then_receive_adds_stock_and_shows_on_order(conn, shop):
    p = pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(shop["blue"]), _line(shop["black"], 30, 800)])
    assert cat.search_variants(conn, "blue")[0]["on_order_qty"] == 20
    assert pur.receive_purchase(conn, p.purchase_id, "2026-06-04") == 2
    row = cat.search_variants(conn, "blue")[0]
    assert (row["stock_qty"], row["on_order_qty"]) == (20, 0)
    assert audit_actions(conn, "purchase", p.purchase_id) == ["CREATE", "RECEIVE"]


def test_second_receive_refused_no_double_stock(conn, shop):
    p = pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(shop["blue"])])
    pur.receive_purchase(conn, p.purchase_id, "2026-06-04")
    with pytest.raises(ValidationError, match="already received"):
        pur.receive_purchase(conn, p.purchase_id, "2026-06-05")
    assert inv.current_stock(conn, shop["blue"]) == 20


def test_duplicate_purchase_submission_creates_one_order(conn, shop):
    a = pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(shop["blue"])], submission_key="po-form-1")
    b = pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(shop["blue"])], submission_key="po-form-1")
    assert b.duplicate and a.purchase_id == b.purchase_id
    assert count(conn, "purchase") == 1 and count(conn, "purchase_line") == 1


def test_pack_rule_warnings_reported_but_actual_quantity_recorded(conn, shop):
    p = pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(shop["blue"], qty=15)])
    assert any("not a whole number of packs" in w for w in p.warnings)
    assert any("minimum order" in w for w in p.warnings)
    assert pur.purchase_lines(conn, p.purchase_id)[0]["quantity"] == 15


@pytest.mark.parametrize("lines, msg", [
    ([], "at least one"),
    ([{"variant_id": 1, "quantity": 0, "actual_unit_cost_paise": 1}], "quantity"),
    ([{"variant_id": 1, "quantity": 5, "actual_unit_cost_paise": -1}], "unit cost"),
    ([{"variant_id": 1, "quantity": 5, "actual_unit_cost_paise": 100, "gst_rate_bp": 20000}], "GST"),
])
def test_invalid_purchase_lines(conn, shop, lines, msg):
    with pytest.raises(ValidationError, match=msg):
        pur.create_purchase(conn, shop["erode"], "2026-06-01", lines)
    assert count(conn, "purchase") == 0


def test_same_item_twice_rejected(conn, shop):
    with pytest.raises(ValidationError, match="appears twice"):
        pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(shop["blue"]), _line(shop["blue"])])


def test_missing_or_unusable_relationships(conn, shop):
    with pytest.raises(NotFoundError):
        pur.create_purchase(conn, 999, "2026-06-01", [_line(shop["blue"])])
    with pytest.raises(NotFoundError):
        pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(999)])
    cat.set_variant_status(conn, shop["black"], "DISCONTINUED", "dropped")
    with pytest.raises(ValidationError, match="discontinued"):
        pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(shop["black"])])
    sup.set_supplier_active(conn, shop["salem"], False, "closed")
    with pytest.raises(ValidationError, match="inactive"):
        pur.create_purchase(conn, shop["salem"], "2026-06-01", [_line(shop["blue"])])


def test_receive_date_rules_and_cancel(conn, shop):
    p = pur.create_purchase(conn, shop["erode"], "2026-06-10", [_line(shop["blue"])])
    with pytest.raises(ValidationError, match="before the order date"):
        pur.receive_purchase(conn, p.purchase_id, "2026-06-01")
    pur.cancel_purchase(conn, p.purchase_id, "Supplier could not deliver")
    with pytest.raises(ValidationError, match="already cancelled"):
        pur.receive_purchase(conn, p.purchase_id, "2026-06-12")
    assert pur.actual_cost_history(conn, shop["blue"]) == []     # cancelled orders are not cost history
    assert inv.current_stock(conn, shop["blue"]) == 0


def test_actual_cost_survives_discontinuation(conn, shop):
    p = pur.create_purchase(conn, shop["erode"], "2026-06-01", [_line(shop["blue"], cost=815)])
    pur.receive_purchase(conn, p.purchase_id, "2026-06-03")
    cat.set_variant_status(conn, shop["blue"], "DISCONTINUED", "replaced by new model")
    [h] = pur.actual_cost_history(conn, shop["blue"])
    assert (h["actual_unit_cost_paise"], h["actual_unit_cost_incl_gst_paise"]) == (815, 962)


def test_settings_update_and_validation(conn):
    diff = settings.update_settings(conn, shop_name="Sri Murugan Stationery", storage_capacity_litres=350,
                                    review_period_months=1, default_budget_paise=2500000)
    assert diff == {"shop_name": "Sri Murugan Stationery", "storage_capacity_litres": 350.0,
                    "default_budget_paise": 2500000}
    assert audit_actions(conn, "shop_settings") == ["UPDATE"]
    for kwargs in ({"shop_name": " "}, {"storage_capacity_litres": -1}, {"storage_capacity_litres": "lots"},
                   {"review_period_months": 0}, {"default_budget_paise": -5}):
        with pytest.raises(ValidationError):
            settings.update_settings(conn, **kwargs)
