"""Service-level fixtures: a small catalogue built through the services themselves."""

import pytest

from smartshop.services import catalogue_service as cat
from smartshop.services import supplier_service as sup


@pytest.fixture
def shop(conn):
    ids = {}
    ids["pens"] = cat.create_category(conn, "Pens")
    ids["gel"] = cat.create_product(conn, ids["pens"], "Gel pen", "0.5 mm gel ink")
    ids["blue"] = cat.create_variant(conn, ids["gel"], "gp-blu-05", "Blue 0.5 mm", 0.01, safety_stock=20)
    ids["black"] = cat.create_variant(conn, ids["gel"], "GP-BLK-05", "Black 0.5 mm", 0.01, safety_stock=20)
    ids["erode"] = sup.create_supplier(conn, "Erode Wholesale", "0424 222 1111")
    ids["salem"] = sup.create_supplier(conn, "Salem Stationers")
    ids["offer_blue_erode"] = sup.add_offer(conn, ids["blue"], ids["erode"], unit_cost_paise=850,
                                            gst_rate_bp=1800, pack_size=10, min_order_packs=2, lead_time_days=3)
    return ids


def audit_actions(conn, entity, entity_id=None):
    sql = "SELECT action FROM audit_log WHERE entity = ?"
    params = [entity]
    if entity_id is not None:
        sql += " AND entity_id = ?"
        params.append(entity_id)
    return [r[0] for r in conn.execute(sql + " ORDER BY id", params)]


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
