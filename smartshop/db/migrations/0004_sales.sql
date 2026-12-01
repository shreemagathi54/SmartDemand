-- 0004_sales: sales corrections without losing history, source tracking, duplicate protection.

-- Dated sales are never deleted: a wrong entry is VOIDED (kept, with a reason) and, if needed,
-- replaced by a new entry. Voided rows are excluded from every total.
ALTER TABLE sales_transaction ADD COLUMN voided_at TEXT;
ALTER TABLE sales_transaction ADD COLUMN void_reason TEXT NOT NULL DEFAULT ''
    CHECK (voided_at IS NULL OR length(trim(void_reason)) > 0);
-- Where the row came from: NULL = typed in manually; otherwise import batch + spreadsheet row number.
ALTER TABLE sales_transaction ADD COLUMN source_row INTEGER CHECK (source_row IS NULL OR source_row >= 1);
ALTER TABLE sales_transaction ADD COLUMN submission_key TEXT;
CREATE UNIQUE INDEX uq_sale_submission ON sales_transaction(submission_key) WHERE submission_key IS NOT NULL;
CREATE INDEX idx_sale_active_variant_date ON sales_transaction(variant_id, sale_date) WHERE voided_at IS NULL;

ALTER TABLE monthly_sales_total ADD COLUMN source_row INTEGER CHECK (source_row IS NULL OR source_row >= 1);
ALTER TABLE monthly_sales_total ADD COLUMN updated_at TEXT;

-- A void is final, and a voided row cannot be changed afterwards.
CREATE TRIGGER sale_void_is_final BEFORE UPDATE ON sales_transaction
WHEN OLD.voided_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'a voided sale cannot be changed'); END;

-- Only the void columns of an active sale may change (corrections = void + new entry).
CREATE TRIGGER sale_only_void_updates BEFORE UPDATE OF variant_id, sale_date, quantity, unit_price_paise,
    import_batch_id, source_row, submission_key ON sales_transaction
BEGIN SELECT RAISE(ABORT, 'sales are corrected by voiding and re-entering, not by editing'); END;

CREATE TRIGGER sale_no_delete BEFORE DELETE ON sales_transaction
BEGIN SELECT RAISE(ABORT, 'sales are never deleted; void the sale instead'); END;

-- D-006 rules re-created so that VOIDED transactions no longer occupy a month.
DROP TRIGGER no_total_where_transactions_insert;
DROP TRIGGER no_total_where_transactions_update;
DROP TRIGGER no_transaction_where_total_insert;
DROP TRIGGER no_transaction_where_total_update;

CREATE TRIGGER no_total_where_transactions_insert BEFORE INSERT ON monthly_sales_total
WHEN EXISTS (SELECT 1 FROM sales_transaction
             WHERE variant_id = NEW.variant_id AND substr(sale_date, 1, 7) = NEW.month AND voided_at IS NULL)
BEGIN SELECT RAISE(ABORT, 'D-006: month already has dated transactions for this variant'); END;

CREATE TRIGGER no_total_where_transactions_update BEFORE UPDATE OF variant_id, month ON monthly_sales_total
WHEN EXISTS (SELECT 1 FROM sales_transaction
             WHERE variant_id = NEW.variant_id AND substr(sale_date, 1, 7) = NEW.month AND voided_at IS NULL)
BEGIN SELECT RAISE(ABORT, 'D-006: month already has dated transactions for this variant'); END;

CREATE TRIGGER no_transaction_where_total_insert BEFORE INSERT ON sales_transaction
WHEN EXISTS (SELECT 1 FROM monthly_sales_total
             WHERE variant_id = NEW.variant_id AND month = substr(NEW.sale_date, 1, 7))
BEGIN SELECT RAISE(ABORT, 'D-006: month already has a monthly total for this variant'); END;

-- (Transaction date/variant can no longer be updated at all; see sale_only_void_updates.)

-- Monthly series: one figure per variant-month, from exactly one source, voided sales excluded.
DROP VIEW v_monthly_sales;
CREATE VIEW v_monthly_sales AS
    SELECT variant_id, month, quantity, 'MONTHLY_TOTAL' AS source, 1 AS entry_count
    FROM monthly_sales_total
    UNION ALL
    SELECT variant_id, substr(sale_date, 1, 7) AS month, SUM(quantity) AS quantity, 'TRANSACTIONS' AS source,
           COUNT(*) AS entry_count
    FROM sales_transaction
    WHERE voided_at IS NULL
    GROUP BY variant_id, substr(sale_date, 1, 7);
