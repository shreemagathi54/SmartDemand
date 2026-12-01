-- 0001_core: shop master data, sales, stock ledger, purchases (actual costs), audit.
-- Conventions (docs/DATABASE_SCHEMA.md):
--   * STRICT tables: SQLite rejects values of the wrong type.
--   * Money = INTEGER paise. GST = INTEGER basis points (18 % = 1800).
--   * Business dates = 'YYYY-MM-DD' (local), months = 'YYYY-MM', timestamps = UTC ISO-8601 'Z'.
--   * Foreign keys default to RESTRICT: nothing is deleted implicitly.
-- Released migrations are never edited; add a new numbered file instead.

-- ---------------------------------------------------------------- metadata
CREATE TABLE app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

-- The data mode (DEMO / REAL / TEST) is written once at creation and can never change.
CREATE TRIGGER app_meta_mode_immutable_update BEFORE UPDATE ON app_meta
WHEN OLD.key = 'mode'
BEGIN SELECT RAISE(ABORT, 'app_meta.mode cannot be changed'); END;

CREATE TRIGGER app_meta_mode_immutable_delete BEFORE DELETE ON app_meta
WHEN OLD.key = 'mode'
BEGIN SELECT RAISE(ABORT, 'app_meta.mode cannot be deleted'); END;

CREATE TRIGGER app_meta_mode_valid BEFORE INSERT ON app_meta
WHEN NEW.key = 'mode' AND NEW.value NOT IN ('DEMO', 'REAL', 'TEST')
BEGIN SELECT RAISE(ABORT, 'app_meta.mode must be DEMO, REAL or TEST'); END;

CREATE TABLE schema_migration (
    version    INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    sha256     TEXT NOT NULL CHECK (length(sha256) = 64),
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;

-- ---------------------------------------------------------------- settings
CREATE TABLE shop_settings (
    id                      INTEGER PRIMARY KEY CHECK (id = 1),       -- exactly one row
    shop_name               TEXT    NOT NULL DEFAULT 'My Stationery Shop' CHECK (length(trim(shop_name)) > 0),
    storage_capacity_litres REAL    NOT NULL DEFAULT 0 CHECK (storage_capacity_litres >= 0),
    review_period_months    INTEGER NOT NULL DEFAULT 1 CHECK (review_period_months BETWEEN 1 AND 6),
    default_budget_paise    INTEGER NOT NULL DEFAULT 0 CHECK (default_budget_paise >= 0),
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;
INSERT INTO shop_settings (id) VALUES (1);

CREATE TRIGGER shop_settings_no_delete BEFORE DELETE ON shop_settings
BEGIN SELECT RAISE(ABORT, 'shop_settings row cannot be deleted'); END;

-- ---------------------------------------------------------------- catalogue
CREATE TABLE category (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(name)) > 0)
) STRICT;

CREATE TABLE product (
    id          INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES category(id) ON DELETE RESTRICT,
    name        TEXT    NOT NULL COLLATE NOCASE CHECK (length(trim(name)) > 0),
    description TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (category_id, name)
) STRICT;

-- A variant is the thing actually sold, stocked, bought and forecast (D-014),
-- e.g. product "Gel pen" -> variant "Blue, 0.5 mm" with its own SKU.
CREATE TABLE variant (
    id                      INTEGER PRIMARY KEY,
    product_id              INTEGER NOT NULL REFERENCES product(id) ON DELETE RESTRICT,
    sku                     TEXT    NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(sku)) > 0),
    label                   TEXT    NOT NULL COLLATE NOCASE CHECK (length(trim(label)) > 0),
    unit                    TEXT    NOT NULL DEFAULT 'piece' CHECK (length(trim(unit)) > 0),
    storage_litres_per_unit REAL    NOT NULL CHECK (storage_litres_per_unit > 0),
    safety_stock            INTEGER NOT NULL DEFAULT 0 CHECK (safety_stock >= 0),
    status                  TEXT    NOT NULL DEFAULT 'ACTIVE'
                                    CHECK (status IN ('ACTIVE', 'PAUSED', 'DISCONTINUED')),
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (product_id, label)
) STRICT;
CREATE INDEX idx_variant_product ON variant(product_id);

-- ---------------------------------------------------------------- suppliers
CREATE TABLE supplier (
    id        INTEGER PRIMARY KEY,
    name      TEXT    NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(name)) > 0),
    phone     TEXT    NOT NULL DEFAULT '',          -- business contact only
    notes     TEXT    NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
) STRICT;

-- Current price list: what a supplier charges for a variant today (estimates use this).
-- Actual paid prices are recorded separately in purchase_line (FR-14).
CREATE TABLE supplier_offer (
    id              INTEGER PRIMARY KEY,
    variant_id      INTEGER NOT NULL REFERENCES variant(id)  ON DELETE RESTRICT,
    supplier_id     INTEGER NOT NULL REFERENCES supplier(id) ON DELETE RESTRICT,
    unit_cost_paise INTEGER NOT NULL CHECK (unit_cost_paise >= 0),          -- excl. GST
    gst_rate_bp     INTEGER NOT NULL DEFAULT 0 CHECK (gst_rate_bp BETWEEN 0 AND 10000),
    pack_size       INTEGER NOT NULL DEFAULT 1 CHECK (pack_size >= 1),
    min_order_packs INTEGER NOT NULL DEFAULT 1 CHECK (min_order_packs >= 1),
    lead_time_days  INTEGER NOT NULL DEFAULT 0 CHECK (lead_time_days >= 0),
    is_available    INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1)),
    is_preferred    INTEGER NOT NULL DEFAULT 0 CHECK (is_preferred IN (0, 1)),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (variant_id, supplier_id)
) STRICT;
CREATE INDEX idx_offer_supplier ON supplier_offer(supplier_id);
-- At most one preferred supplier per variant.
CREATE UNIQUE INDEX uq_offer_one_preferred ON supplier_offer(variant_id) WHERE is_preferred = 1;

-- ---------------------------------------------------------------- sales
CREATE TABLE import_batch (
    id             INTEGER PRIMARY KEY,
    kind           TEXT    NOT NULL CHECK (kind IN ('SALES_TRANSACTIONS', 'MONTHLY_TOTALS')),
    file_name      TEXT    NOT NULL,
    file_sha256    TEXT    NOT NULL CHECK (length(file_sha256) = 64),
    rows_accepted  INTEGER NOT NULL CHECK (rows_accepted >= 0),
    rows_rejected  INTEGER NOT NULL CHECK (rows_rejected >= 0),
    created_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (file_sha256, kind)            -- same file imported twice is detected
) STRICT;

CREATE TABLE sales_transaction (
    id               INTEGER PRIMARY KEY,
    variant_id       INTEGER NOT NULL REFERENCES variant(id) ON DELETE RESTRICT,
    sale_date        TEXT    NOT NULL CHECK (date(sale_date) IS sale_date),   -- valid YYYY-MM-DD
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_paise INTEGER CHECK (unit_price_paise IS NULL OR unit_price_paise >= 0),
    import_batch_id  INTEGER REFERENCES import_batch(id) ON DELETE RESTRICT,
    created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;
CREATE INDEX idx_sale_variant_date ON sales_transaction(variant_id, sale_date);
CREATE INDEX idx_sale_batch ON sales_transaction(import_batch_id);

CREATE TABLE monthly_sales_total (
    id              INTEGER PRIMARY KEY,
    variant_id      INTEGER NOT NULL REFERENCES variant(id) ON DELETE RESTRICT,
    month           TEXT    NOT NULL CHECK (length(month) = 7 AND date(month || '-01') IS month || '-01'),
    quantity        INTEGER NOT NULL CHECK (quantity >= 0),
    import_batch_id INTEGER REFERENCES import_batch(id) ON DELETE RESTRICT,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (variant_id, month)
) STRICT;
CREATE INDEX idx_monthly_batch ON monthly_sales_total(import_batch_id);

-- D-006: a variant-month is EITHER dated transactions OR one monthly total, never both.
CREATE TRIGGER no_total_where_transactions_insert BEFORE INSERT ON monthly_sales_total
WHEN EXISTS (SELECT 1 FROM sales_transaction
             WHERE variant_id = NEW.variant_id AND substr(sale_date, 1, 7) = NEW.month)
BEGIN SELECT RAISE(ABORT, 'D-006: month already has dated transactions for this variant'); END;

CREATE TRIGGER no_total_where_transactions_update BEFORE UPDATE OF variant_id, month ON monthly_sales_total
WHEN EXISTS (SELECT 1 FROM sales_transaction
             WHERE variant_id = NEW.variant_id AND substr(sale_date, 1, 7) = NEW.month)
BEGIN SELECT RAISE(ABORT, 'D-006: month already has dated transactions for this variant'); END;

CREATE TRIGGER no_transaction_where_total_insert BEFORE INSERT ON sales_transaction
WHEN EXISTS (SELECT 1 FROM monthly_sales_total
             WHERE variant_id = NEW.variant_id AND month = substr(NEW.sale_date, 1, 7))
BEGIN SELECT RAISE(ABORT, 'D-006: month already has a monthly total for this variant'); END;

CREATE TRIGGER no_transaction_where_total_update BEFORE UPDATE OF variant_id, sale_date ON sales_transaction
WHEN EXISTS (SELECT 1 FROM monthly_sales_total
             WHERE variant_id = NEW.variant_id AND month = substr(NEW.sale_date, 1, 7))
BEGIN SELECT RAISE(ABORT, 'D-006: month already has a monthly total for this variant'); END;

-- One monthly series per variant, whichever way it was recorded.
CREATE VIEW v_monthly_sales AS
    SELECT variant_id, month, quantity, 'MONTHLY_TOTAL' AS source
    FROM monthly_sales_total
    UNION ALL
    SELECT variant_id, substr(sale_date, 1, 7) AS month, SUM(quantity) AS quantity, 'TRANSACTIONS' AS source
    FROM sales_transaction
    GROUP BY variant_id, substr(sale_date, 1, 7);

-- ---------------------------------------------------------------- purchases (actual cost history)
CREATE TABLE purchase (
    id            INTEGER PRIMARY KEY,
    supplier_id   INTEGER NOT NULL REFERENCES supplier(id) ON DELETE RESTRICT,
    order_date    TEXT    NOT NULL CHECK (date(order_date) IS order_date),
    received_date TEXT    CHECK (received_date IS NULL OR date(received_date) IS received_date),
    status        TEXT    NOT NULL DEFAULT 'ORDERED' CHECK (status IN ('ORDERED', 'RECEIVED', 'CANCELLED')),
    notes         TEXT    NOT NULL DEFAULT '',
    CHECK ((status = 'RECEIVED') = (received_date IS NOT NULL)),
    CHECK (received_date IS NULL OR received_date >= order_date)
) STRICT;
CREATE INDEX idx_purchase_supplier ON purchase(supplier_id);
CREATE INDEX idx_purchase_status ON purchase(status);

CREATE TABLE purchase_line (
    id                     INTEGER PRIMARY KEY,
    purchase_id            INTEGER NOT NULL REFERENCES purchase(id) ON DELETE RESTRICT,
    variant_id             INTEGER NOT NULL REFERENCES variant(id)  ON DELETE RESTRICT,
    quantity               INTEGER NOT NULL CHECK (quantity > 0),
    actual_unit_cost_paise INTEGER NOT NULL CHECK (actual_unit_cost_paise >= 0),   -- excl. GST
    gst_rate_bp            INTEGER NOT NULL DEFAULT 0 CHECK (gst_rate_bp BETWEEN 0 AND 10000),
    UNIQUE (purchase_id, variant_id)
) STRICT;
CREATE INDEX idx_purchase_line_variant ON purchase_line(variant_id);

-- ---------------------------------------------------------------- stock ledger (D-015)
-- Current stock is never stored; it is the sum of movements (see v_variant_stock).
CREATE TABLE stock_movement (
    id                   INTEGER PRIMARY KEY,
    variant_id           INTEGER NOT NULL REFERENCES variant(id) ON DELETE RESTRICT,
    movement_date        TEXT    NOT NULL CHECK (date(movement_date) IS movement_date),
    qty_change           INTEGER NOT NULL CHECK (qty_change <> 0),
    kind                 TEXT    NOT NULL CHECK (kind IN ('OPENING', 'SALE', 'PURCHASE_RECEIPT',
                                                          'ADJUSTMENT', 'RECONCILIATION')),
    sales_transaction_id INTEGER REFERENCES sales_transaction(id) ON DELETE RESTRICT,
    purchase_line_id     INTEGER REFERENCES purchase_line(id)     ON DELETE RESTRICT,
    reason               TEXT    NOT NULL DEFAULT '',
    created_at           TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    -- each kind carries exactly the reference it needs, and the sign it must have
    CHECK ((kind = 'SALE') = (sales_transaction_id IS NOT NULL)),
    CHECK ((kind = 'PURCHASE_RECEIPT') = (purchase_line_id IS NOT NULL)),
    CHECK (kind <> 'SALE' OR qty_change < 0),
    CHECK (kind NOT IN ('PURCHASE_RECEIPT', 'OPENING') OR qty_change > 0),
    CHECK (kind NOT IN ('ADJUSTMENT', 'RECONCILIATION') OR length(trim(reason)) > 0)
) STRICT;
CREATE INDEX idx_stock_variant_date ON stock_movement(variant_id, movement_date);
-- A sale or a received purchase line can affect stock only once.
CREATE UNIQUE INDEX uq_stock_sale ON stock_movement(sales_transaction_id) WHERE sales_transaction_id IS NOT NULL;
CREATE UNIQUE INDEX uq_stock_receipt ON stock_movement(purchase_line_id) WHERE purchase_line_id IS NOT NULL;

CREATE VIEW v_variant_stock AS
    SELECT v.id AS variant_id, COALESCE(SUM(m.qty_change), 0) AS stock_qty
    FROM variant v LEFT JOIN stock_movement m ON m.variant_id = v.id
    GROUP BY v.id;

CREATE VIEW v_on_order AS
    SELECT pl.variant_id, SUM(pl.quantity) AS on_order_qty
    FROM purchase_line pl JOIN purchase p ON p.id = pl.purchase_id
    WHERE p.status = 'ORDERED'
    GROUP BY pl.variant_id;

-- ---------------------------------------------------------------- audit (append-only)
CREATE TABLE audit_log (
    id          INTEGER PRIMARY KEY,
    ts          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    entity      TEXT    NOT NULL CHECK (length(trim(entity)) > 0),
    entity_id   INTEGER,
    action      TEXT    NOT NULL CHECK (length(trim(action)) > 0),
    before_json TEXT    CHECK (before_json IS NULL OR json_valid(before_json)),
    after_json  TEXT    CHECK (after_json IS NULL OR json_valid(after_json)),
    reason      TEXT    NOT NULL DEFAULT ''
) STRICT;
CREATE INDEX idx_audit_entity ON audit_log(entity, entity_id);

CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;

CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
