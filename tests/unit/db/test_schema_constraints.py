"""Every CHECK / UNIQUE / FOREIGN KEY / trigger rule rejects invalid data, and the views compute correctly."""

import sqlite3

import pytest


def ins(conn, table, **cols):
    keys = ", ".join(cols)
    marks = ", ".join("?" for _ in cols)
    return conn.execute(f"INSERT INTO {table} ({keys}) VALUES ({marks})", tuple(cols.values())).lastrowid


def rejects(conn, sql, params=(), match=None):
    with pytest.raises(sqlite3.IntegrityError, match=match):
        conn.execute(sql, params)


# ------------------------------------------------------------------ catalogue
def test_category_name_unique_case_insensitive(conn, seed):
    rejects(conn, "INSERT INTO category (name) VALUES ('PENS')", match="UNIQUE")


def test_blank_names_rejected(conn, seed):
    rejects(conn, "INSERT INTO category (name) VALUES ('   ')", match="CHECK")
    rejects(conn, "INSERT INTO supplier (name) VALUES ('')", match="CHECK")


def test_product_requires_existing_category(conn):
    rejects(conn, "INSERT INTO product (category_id, name) VALUES (999, 'Ghost')", match="FOREIGN KEY")


def test_product_name_unique_within_category(conn, seed):
    rejects(conn, "INSERT INTO product (category_id, name) VALUES (?, 'GEL PEN')", (seed["category"],), match="UNIQUE")


@pytest.mark.parametrize("col, value", [
    ("storage_litres_per_unit", 0.0), ("storage_litres_per_unit", -1.0),
    ("safety_stock", -1), ("status", "SOLD_OUT"),
])
def test_variant_checks(conn, seed, col, value):
    base = dict(product_id=seed["product"], sku="X-1", label="X", storage_litres_per_unit=0.5, safety_stock=0)
    base[col] = value
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        ins(conn, "variant", **base)


def test_variant_sku_unique_case_insensitive(conn, seed):
    rejects(conn, "INSERT INTO variant (product_id, sku, label, storage_litres_per_unit) VALUES (?, 'gp-blu-05', 'Other', 0.1)",
            (seed["product"],), match="UNIQUE")


def test_variant_label_unique_within_product(conn, seed):
    rejects(conn, "INSERT INTO variant (product_id, sku, label, storage_litres_per_unit) VALUES (?, 'NEW', 'blue 0.5 MM', 0.1)",
            (seed["product"],), match="UNIQUE")


def test_cannot_delete_product_that_has_variants(conn, seed):
    rejects(conn, "DELETE FROM product WHERE id = ?", (seed["product"],), match="FOREIGN KEY")


# ------------------------------------------------------------------ suppliers
@pytest.mark.parametrize("col, value", [
    ("unit_cost_paise", -1), ("gst_rate_bp", -1), ("gst_rate_bp", 10001), ("pack_size", 0),
    ("min_order_packs", 0), ("lead_time_days", -1), ("is_available", 2),
])
def test_supplier_offer_checks(conn, seed, col, value):
    sup = ins(conn, "supplier", name="Second Supplier")
    base = dict(variant_id=seed["variant"], supplier_id=sup, unit_cost_paise=900)
    base[col] = value
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        ins(conn, "supplier_offer", **base)


def test_one_offer_per_variant_supplier(conn, seed):
    rejects(conn, "INSERT INTO supplier_offer (variant_id, supplier_id, unit_cost_paise) VALUES (?, ?, 1)",
            (seed["variant"], seed["supplier"]), match="UNIQUE")


def test_only_one_preferred_offer_per_variant(conn, seed):
    conn.execute("UPDATE supplier_offer SET is_preferred = 1 WHERE id = ?", (seed["offer"],))
    sup = ins(conn, "supplier", name="Second Supplier")
    rejects(conn, "INSERT INTO supplier_offer (variant_id, supplier_id, unit_cost_paise, is_preferred) VALUES (?, ?, 1, 1)",
            (seed["variant"], sup), match="UNIQUE")


# ------------------------------------------------------------------ sales
@pytest.mark.parametrize("sale_date", ["2026-02-30", "2026-13-01", "26-01-05", "2026/01/05", "yesterday"])
def test_invalid_sale_dates_rejected(conn, seed, sale_date):
    rejects(conn, "INSERT INTO sales_transaction (variant_id, sale_date, quantity) VALUES (?, ?, 1)",
            (seed["variant"], sale_date), match="CHECK")


@pytest.mark.parametrize("qty", [0, -3])
def test_transaction_quantity_must_be_positive(conn, seed, qty):
    rejects(conn, "INSERT INTO sales_transaction (variant_id, sale_date, quantity) VALUES (?, '2026-01-05', ?)",
            (seed["variant"], qty), match="CHECK")


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "2026-01-01", "Jan-26"])
def test_invalid_months_rejected(conn, seed, month):
    rejects(conn, "INSERT INTO monthly_sales_total (variant_id, month, quantity) VALUES (?, ?, 5)",
            (seed["variant"], month), match="CHECK")


def test_monthly_total_unique_per_variant_month(conn, seed):
    ins(conn, "monthly_sales_total", variant_id=seed["variant"], month="2026-01", quantity=5)
    rejects(conn, "INSERT INTO monthly_sales_total (variant_id, month, quantity) VALUES (?, '2026-01', 7)",
            (seed["variant"],), match="UNIQUE")


def test_d006_total_rejected_when_month_has_transactions(conn, seed):
    ins(conn, "sales_transaction", variant_id=seed["variant"], sale_date="2026-03-10", quantity=4)
    rejects(conn, "INSERT INTO monthly_sales_total (variant_id, month, quantity) VALUES (?, '2026-03', 120)",
            (seed["variant"],), match="D-006")


def test_d006_transaction_rejected_when_month_has_total(conn, seed):
    ins(conn, "monthly_sales_total", variant_id=seed["variant"], month="2026-03", quantity=120)
    rejects(conn, "INSERT INTO sales_transaction (variant_id, sale_date, quantity) VALUES (?, '2026-03-15', 2)",
            (seed["variant"],), match="D-006")


def test_d006_also_enforced_on_update(conn, seed):
    ins(conn, "monthly_sales_total", variant_id=seed["variant"], month="2026-03", quantity=120)
    t = ins(conn, "sales_transaction", variant_id=seed["variant"], sale_date="2026-04-01", quantity=2)
    # since migration 0004 a sale cannot be edited at all (corrections = void + re-enter)
    rejects(conn, "UPDATE sales_transaction SET sale_date = '2026-03-31' WHERE id = ?", (t,), match="voiding")
    m = ins(conn, "monthly_sales_total", variant_id=seed["variant"], month="2026-05", quantity=1)
    rejects(conn, "UPDATE monthly_sales_total SET month = '2026-04' WHERE id = ?", (m,), match="D-006")


def test_d006_different_variants_do_not_conflict(conn, seed):
    v2 = ins(conn, "variant", product_id=seed["product"], sku="GP-BLK-05", label="Black 0.5 mm", storage_litres_per_unit=0.01)
    ins(conn, "sales_transaction", variant_id=seed["variant"], sale_date="2026-03-10", quantity=4)
    ins(conn, "monthly_sales_total", variant_id=v2, month="2026-03", quantity=50)  # allowed


def test_duplicate_import_file_detected(conn):
    h = "a" * 64
    ins(conn, "import_batch", kind="SALES_TRANSACTIONS", file_name="jan.csv", file_sha256=h, rows_accepted=10, rows_rejected=0)
    rejects(conn, "INSERT INTO import_batch (kind, file_name, file_sha256, rows_accepted, rows_rejected) "
                  "VALUES ('SALES_TRANSACTIONS', 'renamed.csv', ?, 10, 0)", (h,), match="UNIQUE")


def test_v_monthly_sales_combines_sources_without_double_counting(conn, seed):
    v = seed["variant"]
    ins(conn, "sales_transaction", variant_id=v, sale_date="2026-02-01", quantity=3)
    ins(conn, "sales_transaction", variant_id=v, sale_date="2026-02-20", quantity=4)
    ins(conn, "monthly_sales_total", variant_id=v, month="2026-01", quantity=30)
    rows = conn.execute("SELECT month, quantity, source FROM v_monthly_sales WHERE variant_id = ? ORDER BY month", (v,))
    assert [tuple(r) for r in rows] == [("2026-01", 30, "MONTHLY_TOTAL"), ("2026-02", 7, "TRANSACTIONS")]


# ------------------------------------------------------------------ stock ledger
def test_adjustment_requires_reason(conn, seed):
    rejects(conn, "INSERT INTO stock_movement (variant_id, movement_date, qty_change, kind) VALUES (?, '2026-01-01', -2, 'ADJUSTMENT')",
            (seed["variant"],), match="CHECK")


def test_sale_movement_must_reference_a_sale_and_be_negative(conn, seed):
    rejects(conn, "INSERT INTO stock_movement (variant_id, movement_date, qty_change, kind) VALUES (?, '2026-01-01', -2, 'SALE')",
            (seed["variant"],), match="CHECK")
    t = ins(conn, "sales_transaction", variant_id=seed["variant"], sale_date="2026-01-01", quantity=2)
    rejects(conn, "INSERT INTO stock_movement (variant_id, movement_date, qty_change, kind, sales_transaction_id) "
                  "VALUES (?, '2026-01-01', 2, 'SALE', ?)", (seed["variant"], t), match="CHECK")


def test_same_sale_cannot_reduce_stock_twice(conn, seed):
    t = ins(conn, "sales_transaction", variant_id=seed["variant"], sale_date="2026-01-01", quantity=2)
    sql = ("INSERT INTO stock_movement (variant_id, movement_date, qty_change, kind, sales_transaction_id) "
           "VALUES (?, '2026-01-01', -2, 'SALE', ?)")
    conn.execute(sql, (seed["variant"], t))
    rejects(conn, sql, (seed["variant"], t), match="UNIQUE")


def test_zero_quantity_movement_rejected(conn, seed):
    rejects(conn, "INSERT INTO stock_movement (variant_id, movement_date, qty_change, kind) VALUES (?, '2026-01-01', 0, 'OPENING')",
            (seed["variant"],), match="CHECK")


def test_v_variant_stock_is_ledger_sum_and_zero_without_movements(conn, seed):
    v = seed["variant"]
    ins(conn, "stock_movement", variant_id=v, movement_date="2026-01-01", qty_change=50, kind="OPENING")
    ins(conn, "stock_movement", variant_id=v, movement_date="2026-01-09", qty_change=-3, kind="ADJUSTMENT", reason="damaged")
    v2 = ins(conn, "variant", product_id=seed["product"], sku="NEW-1", label="New", storage_litres_per_unit=0.1)
    stock = dict(conn.execute("SELECT variant_id, stock_qty FROM v_variant_stock").fetchall())
    assert stock == {v: 47, v2: 0}


# ------------------------------------------------------------------ purchases
def test_purchase_status_and_received_date_must_agree(conn, seed):
    rejects(conn, "INSERT INTO purchase (supplier_id, order_date, status) VALUES (?, '2026-01-01', 'RECEIVED')",
            (seed["supplier"],), match="CHECK")
    rejects(conn, "INSERT INTO purchase (supplier_id, order_date, received_date, status) VALUES (?, '2026-01-01', '2026-01-05', 'ORDERED')",
            (seed["supplier"],), match="CHECK")
    rejects(conn, "INSERT INTO purchase (supplier_id, order_date, received_date, status) VALUES (?, '2026-01-10', '2026-01-05', 'RECEIVED')",
            (seed["supplier"],), match="CHECK")


def test_on_order_counts_only_open_purchases_and_receipt_once(conn, seed):
    v = seed["variant"]
    open_po = ins(conn, "purchase", supplier_id=seed["supplier"], order_date="2026-01-01")
    line = ins(conn, "purchase_line", purchase_id=open_po, variant_id=v, quantity=40, actual_unit_cost_paise=820)
    done_po = ins(conn, "purchase", supplier_id=seed["supplier"], order_date="2026-01-01",
                  received_date="2026-01-03", status="RECEIVED")
    done_line = ins(conn, "purchase_line", purchase_id=done_po, variant_id=v, quantity=10, actual_unit_cost_paise=800)
    assert conn.execute("SELECT on_order_qty FROM v_on_order WHERE variant_id = ?", (v,)).fetchone()[0] == 40
    sql = ("INSERT INTO stock_movement (variant_id, movement_date, qty_change, kind, purchase_line_id) "
           "VALUES (?, '2026-01-03', 10, 'PURCHASE_RECEIPT', ?)")
    conn.execute(sql, (v, done_line))
    rejects(conn, sql, (v, done_line), match="UNIQUE")
    assert line


def test_actual_cost_kept_separately_from_price_list(conn, seed):
    po = ins(conn, "purchase", supplier_id=seed["supplier"], order_date="2026-01-01")
    ins(conn, "purchase_line", purchase_id=po, variant_id=seed["variant"], quantity=10, actual_unit_cost_paise=799)
    conn.execute("UPDATE supplier_offer SET unit_cost_paise = 900 WHERE id = ?", (seed["offer"],))
    assert conn.execute("SELECT actual_unit_cost_paise FROM purchase_line").fetchone()[0] == 799


# ------------------------------------------------------------------ settings / meta / audit
def test_settings_single_row_and_undeletable(conn):
    rejects(conn, "INSERT INTO shop_settings (id) VALUES (2)", match="CHECK")
    rejects(conn, "DELETE FROM shop_settings", match="cannot be deleted")
    rejects(conn, "UPDATE shop_settings SET review_period_months = 0", match="CHECK")


def test_mode_cannot_be_changed_or_deleted(conn):
    rejects(conn, "UPDATE app_meta SET value = 'REAL' WHERE key = 'mode'", match="cannot be changed")
    rejects(conn, "DELETE FROM app_meta WHERE key = 'mode'", match="cannot be deleted")


def test_audit_log_is_append_only(conn):
    from smartshop.db.repositories import audit
    aid = audit.record(conn, "variant", 1, "UPDATE", {"safety_stock": 5}, {"safety_stock": 8}, "festival season")
    rejects(conn, "UPDATE audit_log SET reason = 'x' WHERE id = ?", (aid,), match="append-only")
    rejects(conn, "DELETE FROM audit_log WHERE id = ?", (aid,), match="append-only")
    [event] = audit.history(conn, "variant", 1)
    assert event["before"] == {"safety_stock": 5} and event["after"] == {"safety_stock": 8}


def test_audit_rejects_invalid_json(conn):
    rejects(conn, "INSERT INTO audit_log (entity, action, after_json) VALUES ('x', 'y', '{not json')", match="CHECK")


# ------------------------------------------------------------------ forecasts & recommendations
@pytest.fixture
def plan(conn, seed):
    fr = ins(conn, "forecast_run", as_of_month="2026-09", history_months=12)
    rr = ins(conn, "recommendation_run", forecast_run_id=fr, budget_paise=500000, storage_free_litres=20.0,
             review_period_months=1)
    line = ins(conn, "recommendation_line", run_id=rr, variant_id=seed["variant"], supplier_offer_id=seed["offer"],
               urgency="HIGH", target_qty=25, recommended_packs=3, pack_size_snapshot=10,
               unit_cost_paise_snapshot=850, gst_rate_bp_snapshot=1800, reason_code="FULL_TARGET",
               explanation="Forecast 18/month, stock 5, safety 10")
    return {"forecast_run": fr, "rec_run": rr, "line": line, **seed}


def test_only_one_chosen_method_per_variant_and_it_needs_a_reason(conn, plan):
    base = dict(run_id=plan["forecast_run"], variant_id=plan["variant"], mae=2.0, n_folds=4)
    ins(conn, "forecast_evaluation", method="naive", is_chosen=1, reason="lowest MAE", **base)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        ins(conn, "forecast_evaluation", method="ses", is_chosen=1, reason="also lowest", **base)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        ins(conn, "forecast_evaluation", method="trend", is_chosen=1, reason="", **{**base, "variant_id": plan["variant"]})


def test_forecast_range_must_contain_forecast_or_be_absent(conn, plan):
    sql = ("INSERT INTO forecast_result (run_id, variant_id, target_month, forecast_qty, range_low, range_high) "
           "VALUES (?, ?, ?, ?, ?, ?)")
    rejects(conn, sql, (plan["forecast_run"], plan["variant"], "2026-10", 20, 25, 30), match="CHECK")   # outside
    rejects(conn, sql, (plan["forecast_run"], plan["variant"], "2026-10", 20, 15, None), match="CHECK")  # half range
    conn.execute(sql, (plan["forecast_run"], plan["variant"], "2026-10", 20, None, None))   # no range: allowed
    conn.execute(sql, (plan["forecast_run"], plan["variant"], "2026-11", 20, 15, 30))


def test_deleting_forecast_run_cascades_only_to_its_derived_rows(conn, plan):
    fr2 = ins(conn, "forecast_run", as_of_month="2026-08", history_months=11)
    ins(conn, "forecast_result", run_id=fr2, variant_id=plan["variant"], target_month="2026-09",
        forecast_qty=10, range_low=8, range_high=12)
    conn.execute("DELETE FROM forecast_run WHERE id = ?", (fr2,))
    assert conn.execute("SELECT COUNT(*) FROM forecast_result").fetchone()[0] == 0
    # but a forecast run that a recommendation depends on cannot be deleted
    rejects(conn, "DELETE FROM forecast_run WHERE id = ?", (plan["forecast_run"],), match="FOREIGN KEY")


def test_recommendation_line_is_immutable(conn, plan):
    rejects(conn, "UPDATE recommendation_line SET recommended_packs = 9 WHERE id = ?", (plan["line"],), match="immutable")


def test_buying_requires_offer_and_price_snapshot(conn, plan):
    rejects(conn, "INSERT INTO recommendation_line (run_id, variant_id, urgency, target_qty, recommended_packs, reason_code, explanation) "
                  "VALUES (?, ?, 'HIGH', 10, 1, 'X', 'y')", (plan["rec_run"], plan["variant"]), match="CHECK")


def test_override_preserves_original_and_needs_reason(conn, plan):
    rejects(conn, "INSERT INTO recommendation_override (line_id, override_packs, reason) VALUES (?, 2, ' ')",
            (plan["line"],), match="CHECK")
    ins(conn, "recommendation_override", line_id=plan["line"], override_packs=2, reason="Shelf space for school bags")
    rejects(conn, "INSERT INTO recommendation_override (line_id, override_packs, reason) VALUES (?, 1, 'again')",
            (plan["line"],), match="UNIQUE")
    r = conn.execute("SELECT * FROM v_recommendation_line WHERE line_id = ?", (plan["line"],)).fetchone()
    assert (r["original_packs"], r["override_packs"], r["effective_packs"], r["effective_qty"]) == (3, 2, 2, 20)
    # 3 packs x 10 x Rs 8.50 = Rs 255.00; + 18 % GST = Rs 300.90 -> 30090 paise (exact integer maths)
    assert r["original_cash_paise"] == 30090
    # 2 packs x 10 x Rs 8.50 = Rs 170.00; + 18 % = Rs 200.60
    assert r["effective_cash_paise"] == 20060


def test_estimated_cost_rounds_half_up_to_nearest_paisa(conn, plan):
    # 1 pack x 1 unit x 10 paise x 1.05 = 10.5 paise -> rounds half up to 11
    line5 = ins(conn, "recommendation_line", run_id=plan["rec_run"], variant_id=ins(
        conn, "variant", product_id=plan["product"], sku="R1", label="R1", storage_litres_per_unit=0.1),
        supplier_offer_id=plan["offer"], urgency="NORMAL", target_qty=1, recommended_packs=1, pack_size_snapshot=1,
        unit_cost_paise_snapshot=10, gst_rate_bp_snapshot=500, reason_code="X", explanation="rounding check")
    assert conn.execute("SELECT original_cash_paise FROM v_recommendation_line WHERE line_id = ?",
                        (line5,)).fetchone()[0] == 11


def test_purchase_line_can_trace_back_to_recommendation(conn, plan):
    po = ins(conn, "purchase", supplier_id=plan["supplier"], order_date="2026-10-01")
    ins(conn, "purchase_line", purchase_id=po, variant_id=plan["variant"], quantity=20,
        actual_unit_cost_paise=840, recommendation_line_id=plan["line"])
    rejects(conn, "INSERT INTO purchase_line (purchase_id, variant_id, quantity, actual_unit_cost_paise, recommendation_line_id) "
                  "VALUES (?, ?, 1, 1, 9999)", (po, ins(conn, "variant", product_id=plan["product"], sku="T2", label="T2",
                                                          storage_litres_per_unit=0.1)), match="FOREIGN KEY")
