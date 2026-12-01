-- 0002_planning: forecast runs, purchase recommendations (estimates) and owner overrides.
-- Kept as a separate migration so the 1 -> 2 upgrade path is exercised on real data.

-- ---------------------------------------------------------------- forecasts
CREATE TABLE forecast_run (
    id              INTEGER PRIMARY KEY,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    as_of_month     TEXT    NOT NULL CHECK (length(as_of_month) = 7 AND date(as_of_month || '-01') IS as_of_month || '-01'),
    horizon_months  INTEGER NOT NULL DEFAULT 3 CHECK (horizon_months BETWEEN 1 AND 12),
    history_months  INTEGER NOT NULL CHECK (history_months BETWEEN 1 AND 12)
) STRICT;

-- Accuracy of every candidate method on historical holdout data (FR-09).
CREATE TABLE forecast_evaluation (
    run_id     INTEGER NOT NULL REFERENCES forecast_run(id) ON DELETE CASCADE,
    variant_id INTEGER NOT NULL REFERENCES variant(id)      ON DELETE RESTRICT,
    method     TEXT    NOT NULL CHECK (length(trim(method)) > 0),
    mae        REAL    CHECK (mae IS NULL OR mae >= 0),     -- NULL = not enough history to evaluate
    rmse       REAL    CHECK (rmse IS NULL OR rmse >= 0),
    wape       REAL    CHECK (wape IS NULL OR wape >= 0),   -- NULL when total actual demand is 0
    bias       REAL,
    n_folds    INTEGER NOT NULL DEFAULT 0 CHECK (n_folds >= 0),
    is_chosen  INTEGER NOT NULL DEFAULT 0 CHECK (is_chosen IN (0, 1)),
    reason     TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (run_id, variant_id, method),
    CHECK (is_chosen = 0 OR length(trim(reason)) > 0)       -- the chosen method must say why
) STRICT;
CREATE UNIQUE INDEX uq_eval_one_chosen ON forecast_evaluation(run_id, variant_id) WHERE is_chosen = 1;
CREATE INDEX idx_eval_variant ON forecast_evaluation(variant_id);

-- Forecasts of the chosen method only (the method name lives in forecast_evaluation).
CREATE TABLE forecast_result (
    run_id       INTEGER NOT NULL REFERENCES forecast_run(id) ON DELETE CASCADE,
    variant_id   INTEGER NOT NULL REFERENCES variant(id)      ON DELETE RESTRICT,
    target_month TEXT    NOT NULL CHECK (length(target_month) = 7 AND date(target_month || '-01') IS target_month || '-01'),
    forecast_qty REAL    NOT NULL CHECK (forecast_qty >= 0),
    lower_qty    REAL    NOT NULL CHECK (lower_qty >= 0),
    upper_qty    REAL    NOT NULL,
    flags        TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(flags) AND json_type(flags) = 'array'),
    PRIMARY KEY (run_id, variant_id, target_month),
    CHECK (lower_qty <= forecast_qty AND forecast_qty <= upper_qty)
) STRICT;
CREATE INDEX idx_result_variant ON forecast_result(variant_id);

-- ---------------------------------------------------------------- recommendations (estimates)
CREATE TABLE recommendation_run (
    id                   INTEGER PRIMARY KEY,
    forecast_run_id      INTEGER NOT NULL REFERENCES forecast_run(id) ON DELETE RESTRICT,
    created_at           TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    budget_paise         INTEGER NOT NULL CHECK (budget_paise >= 0),
    storage_free_litres  REAL    NOT NULL CHECK (storage_free_litres >= 0),
    review_period_months INTEGER NOT NULL CHECK (review_period_months BETWEEN 1 AND 6),
    status               TEXT    NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'FINALISED', 'DISCARDED'))
) STRICT;

-- Original recommendation. Immutable once written; prices are snapshots so later
-- price-list edits do not rewrite history. Estimated cost is derived (see view).
CREATE TABLE recommendation_line (
    id                       INTEGER PRIMARY KEY,
    run_id                   INTEGER NOT NULL REFERENCES recommendation_run(id) ON DELETE RESTRICT,
    variant_id               INTEGER NOT NULL REFERENCES variant(id)            ON DELETE RESTRICT,
    supplier_offer_id        INTEGER REFERENCES supplier_offer(id)               ON DELETE RESTRICT,
    urgency                  TEXT    NOT NULL CHECK (urgency IN ('CRITICAL', 'HIGH', 'NORMAL', 'NONE')),
    target_qty               INTEGER NOT NULL CHECK (target_qty >= 0),
    recommended_packs        INTEGER NOT NULL CHECK (recommended_packs >= 0),
    pack_size_snapshot       INTEGER CHECK (pack_size_snapshot IS NULL OR pack_size_snapshot >= 1),
    unit_cost_paise_snapshot INTEGER CHECK (unit_cost_paise_snapshot IS NULL OR unit_cost_paise_snapshot >= 0),
    gst_rate_bp_snapshot     INTEGER CHECK (gst_rate_bp_snapshot IS NULL OR gst_rate_bp_snapshot BETWEEN 0 AND 10000),
    reason_code              TEXT    NOT NULL CHECK (length(trim(reason_code)) > 0),
    explanation              TEXT    NOT NULL CHECK (length(trim(explanation)) > 0),
    UNIQUE (run_id, variant_id),
    -- buying anything requires a supplier offer and its price snapshot
    CHECK (recommended_packs = 0 OR (supplier_offer_id IS NOT NULL AND pack_size_snapshot IS NOT NULL
                                     AND unit_cost_paise_snapshot IS NOT NULL AND gst_rate_bp_snapshot IS NOT NULL))
) STRICT;
CREATE INDEX idx_rec_line_variant ON recommendation_line(variant_id);

CREATE TRIGGER recommendation_line_immutable BEFORE UPDATE ON recommendation_line
BEGIN SELECT RAISE(ABORT, 'recommendation_line is immutable; record an override instead'); END;

-- Owner decision beside the original (FR-13). Editable; edits are audited by the service.
CREATE TABLE recommendation_override (
    line_id        INTEGER PRIMARY KEY REFERENCES recommendation_line(id) ON DELETE RESTRICT,
    override_packs INTEGER NOT NULL CHECK (override_packs >= 0),
    reason         TEXT    NOT NULL CHECK (length(trim(reason)) > 0),
    created_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;

-- Purchase lines may record which recommendation they came from (traceability).
ALTER TABLE purchase_line ADD COLUMN recommendation_line_id INTEGER
    REFERENCES recommendation_line(id) ON DELETE RESTRICT;

-- Original vs effective quantity and estimated GST-inclusive cost, computed in integer paise
-- with round-half-up: (amount * (10000 + gst_bp) + 5000) / 10000.
CREATE VIEW v_recommendation_line AS
    SELECT l.id AS line_id, l.run_id, l.variant_id, l.supplier_offer_id, l.urgency,
           l.target_qty, l.reason_code, l.explanation,
           l.recommended_packs                                   AS original_packs,
           o.override_packs,
           COALESCE(o.override_packs, l.recommended_packs)       AS effective_packs,
           COALESCE(o.override_packs, l.recommended_packs) * COALESCE(l.pack_size_snapshot, 0) AS effective_qty,
           (l.recommended_packs * COALESCE(l.pack_size_snapshot, 0) * COALESCE(l.unit_cost_paise_snapshot, 0)
              * (10000 + COALESCE(l.gst_rate_bp_snapshot, 0)) + 5000) / 10000           AS original_est_cost_paise,
           (COALESCE(o.override_packs, l.recommended_packs) * COALESCE(l.pack_size_snapshot, 0)
              * COALESCE(l.unit_cost_paise_snapshot, 0)
              * (10000 + COALESCE(l.gst_rate_bp_snapshot, 0)) + 5000) / 10000           AS effective_est_cost_paise,
           o.reason AS override_reason
    FROM recommendation_line l
    LEFT JOIN recommendation_override o ON o.line_id = l.id;
