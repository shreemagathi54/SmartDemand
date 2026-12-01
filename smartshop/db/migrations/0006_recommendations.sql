-- 0006_recommendations: GST price basis, plan metadata/snapshots, override safeguards, basis-aware costs.

-- Whether an entered supplier price already includes GST (0 = excludes GST, the Phase 3 meaning).
ALTER TABLE supplier_offer ADD COLUMN price_includes_gst INTEGER NOT NULL DEFAULT 0 CHECK (price_includes_gst IN (0, 1));

-- Plan metadata (temporary plan values live here, never in shop_settings).
ALTER TABLE recommendation_run ADD COLUMN algorithm_version TEXT NOT NULL DEFAULT '';
ALTER TABLE recommendation_run ADD COLUMN settings_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(settings_json));
ALTER TABLE recommendation_run ADD COLUMN input_sha256 TEXT;
ALTER TABLE recommendation_run ADD COLUMN include_gst INTEGER NOT NULL DEFAULT 1 CHECK (include_gst IN (0, 1));
ALTER TABLE recommendation_run ADD COLUMN cost_basis TEXT NOT NULL DEFAULT 'ESTIMATED'
    CHECK (cost_basis IN ('ESTIMATED', 'LAST_ACTUAL'));
ALTER TABLE recommendation_run ADD COLUMN storage_capacity_litres REAL NOT NULL DEFAULT 0 CHECK (storage_capacity_litres >= 0);
ALTER TABLE recommendation_run ADD COLUMN storage_used_before REAL NOT NULL DEFAULT 0 CHECK (storage_used_before >= 0);
ALTER TABLE recommendation_run ADD COLUMN notes_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(notes_json));
ALTER TABLE recommendation_run ADD COLUMN note TEXT NOT NULL DEFAULT '';

-- Per-line snapshot of inputs and the calculation (recommendation_line stays immutable).
ALTER TABLE recommendation_line ADD COLUMN price_basis_snapshot TEXT CHECK (price_basis_snapshot IS NULL OR price_basis_snapshot IN ('EXCL', 'INCL'));
ALTER TABLE recommendation_line ADD COLUMN cost_source TEXT NOT NULL DEFAULT '';
ALTER TABLE recommendation_line ADD COLUMN min_order_packs_snapshot INTEGER CHECK (min_order_packs_snapshot IS NULL OR min_order_packs_snapshot >= 1);
ALTER TABLE recommendation_line ADD COLUMN storage_litres_per_unit_snapshot REAL NOT NULL DEFAULT 0 CHECK (storage_litres_per_unit_snapshot >= 0);
ALTER TABLE recommendation_line ADD COLUMN priority INTEGER NOT NULL DEFAULT 0 CHECK (priority >= 0);
ALTER TABLE recommendation_line ADD COLUMN need_qty INTEGER NOT NULL DEFAULT 0 CHECK (need_qty >= 0);
ALTER TABLE recommendation_line ADD COLUMN protect_qty INTEGER NOT NULL DEFAULT 0 CHECK (protect_qty >= 0);
ALTER TABLE recommendation_line ADD COLUMN packs_wanted INTEGER NOT NULL DEFAULT 0 CHECK (packs_wanted >= 0);
ALTER TABLE recommendation_line ADD COLUMN inputs_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(inputs_json));

ALTER TABLE recommendation_override ADD COLUMN violations_json TEXT NOT NULL DEFAULT '[]'
    CHECK (json_valid(violations_json) AND json_type(violations_json) = 'array');
ALTER TABLE recommendation_override ADD COLUMN updated_at TEXT;

-- A saved plan's inputs never change; only its status moves DRAFT -> FINALISED or DISCARDED, once.
CREATE TRIGGER recommendation_run_frozen BEFORE UPDATE OF forecast_run_id, created_at, budget_paise,
    storage_free_litres, review_period_months, algorithm_version, settings_json, input_sha256, include_gst,
    cost_basis, storage_capacity_litres, storage_used_before, notes_json, note ON recommendation_run
BEGIN SELECT RAISE(ABORT, 'a saved plan cannot be edited; create a new plan'); END;

CREATE TRIGGER recommendation_run_status_once BEFORE UPDATE OF status ON recommendation_run
WHEN OLD.status <> 'DRAFT' OR NEW.status = 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'plan status can only change once, from DRAFT to FINALISED or DISCARDED'); END;

CREATE TRIGGER recommendation_override_draft_only_insert BEFORE INSERT ON recommendation_override
WHEN (SELECT r.status FROM recommendation_run r JOIN recommendation_line l ON l.run_id = r.id
      WHERE l.id = NEW.line_id) <> 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'overrides are only allowed on a DRAFT plan'); END;

CREATE TRIGGER recommendation_override_draft_only_update BEFORE UPDATE ON recommendation_override
WHEN (SELECT r.status FROM recommendation_run r JOIN recommendation_line l ON l.run_id = r.id
      WHERE l.id = NEW.line_id) <> 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'overrides are only allowed on a DRAFT plan'); END;

CREATE TRIGGER recommendation_override_draft_only_delete BEFORE DELETE ON recommendation_override
WHEN (SELECT r.status FROM recommendation_run r JOIN recommendation_line l ON l.run_id = r.id
      WHERE l.id = OLD.line_id) <> 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'overrides are only allowed on a DRAFT plan'); END;

-- Costs per line, original vs effective (after override), with the GST price basis and the plan's
-- include-GST choice. Same formulas as smartshop/optimization/costing.py (a test checks they agree):
--   EXCL: excl = q*p; gst = round(excl*r/10000);         cash = excl + gst
--   INCL: cash = q*p; gst = round(cash*r/(10000 + r));   excl = cash - gst
-- round(n/d) half-up for n, d >= 0 is (2n + d) / (2d) in integer arithmetic.
DROP VIEW v_recommendation_line;
CREATE VIEW v_recommendation_line AS
WITH base AS (
    SELECT l.*, o.override_packs, o.reason AS override_reason, o.violations_json AS override_violations_json,
           r.include_gst,
           COALESCE(o.override_packs, l.recommended_packs) AS eff_packs,
           COALESCE(l.unit_cost_paise_snapshot, 0) AS p, COALESCE(l.gst_rate_bp_snapshot, 0) AS r_bp,
           COALESCE(l.pack_size_snapshot, 0) AS pk, COALESCE(l.price_basis_snapshot, 'EXCL') AS basis
    FROM recommendation_line l
    JOIN recommendation_run r ON r.id = l.run_id
    LEFT JOIN recommendation_override o ON o.line_id = l.id
), amounts AS (
    SELECT base.*,
           recommended_packs * pk AS orig_qty, eff_packs * pk AS eff_qty,
           recommended_packs * pk * p AS orig_amt, eff_packs * pk * p AS eff_amt
    FROM base
), taxed AS (
    SELECT amounts.*,
           CASE basis WHEN 'EXCL' THEN (2 * orig_amt * r_bp + 10000) / 20000
                      ELSE (2 * orig_amt * r_bp + (10000 + r_bp)) / (2 * (10000 + r_bp)) END AS orig_gst,
           CASE basis WHEN 'EXCL' THEN (2 * eff_amt * r_bp + 10000) / 20000
                      ELSE (2 * eff_amt * r_bp + (10000 + r_bp)) / (2 * (10000 + r_bp)) END AS eff_gst
    FROM amounts
)
SELECT id AS line_id, run_id, variant_id, supplier_offer_id, urgency, priority, target_qty, need_qty, protect_qty,
       packs_wanted, reason_code, explanation, cost_source, basis AS price_basis, include_gst,
       recommended_packs AS original_packs, override_packs, eff_packs AS effective_packs,
       orig_qty AS original_qty, eff_qty AS effective_qty,
       CASE basis WHEN 'EXCL' THEN orig_amt ELSE orig_amt - orig_gst END AS original_excl_paise,
       orig_gst AS original_gst_paise,
       CASE basis WHEN 'EXCL' THEN orig_amt + orig_gst ELSE orig_amt END AS original_cash_paise,
       CASE basis WHEN 'EXCL' THEN eff_amt ELSE eff_amt - eff_gst END AS effective_excl_paise,
       eff_gst AS effective_gst_paise,
       CASE basis WHEN 'EXCL' THEN eff_amt + eff_gst ELSE eff_amt END AS effective_cash_paise,
       CASE WHEN include_gst = 1 THEN (CASE basis WHEN 'EXCL' THEN orig_amt + orig_gst ELSE orig_amt END)
            ELSE (CASE basis WHEN 'EXCL' THEN orig_amt ELSE orig_amt - orig_gst END) END AS original_budget_paise,
       CASE WHEN include_gst = 1 THEN (CASE basis WHEN 'EXCL' THEN eff_amt + eff_gst ELSE eff_amt END)
            ELSE (CASE basis WHEN 'EXCL' THEN eff_amt ELSE eff_amt - eff_gst END) END AS effective_budget_paise,
       orig_qty * storage_litres_per_unit_snapshot AS original_litres,
       eff_qty * storage_litres_per_unit_snapshot AS effective_litres,
       override_reason, override_violations_json
FROM taxed;
