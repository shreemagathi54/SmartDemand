-- 0005_forecasting: reproducible, immutable forecast runs.
-- A run stores its algorithm version, settings, a fingerprint and a COPY of the exact monthly
-- inputs, so it can be re-computed and checked later even if sales are corrected afterwards.

ALTER TABLE forecast_run ADD COLUMN algorithm_version TEXT NOT NULL DEFAULT '';
ALTER TABLE forecast_run ADD COLUMN settings_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(settings_json));
ALTER TABLE forecast_run ADD COLUMN input_sha256 TEXT;
ALTER TABLE forecast_run ADD COLUMN variant_count INTEGER NOT NULL DEFAULT 0 CHECK (variant_count >= 0);
ALTER TABLE forecast_run ADD COLUMN note TEXT NOT NULL DEFAULT '';

-- Per-variant outcome of a run (status, how the method was chosen, quality flags, explanation).
CREATE TABLE forecast_variant (
    run_id          INTEGER NOT NULL REFERENCES forecast_run(id) ON DELETE CASCADE,
    variant_id      INTEGER NOT NULL REFERENCES variant(id)      ON DELETE RESTRICT,
    status          TEXT    NOT NULL CHECK (status IN ('NO_DATA', 'UNTESTED', 'TESTED')),
    months_used     INTEGER NOT NULL CHECK (months_used >= 0),
    selection_mode  TEXT    CHECK (selection_mode IS NULL OR selection_mode IN ('AUTO', 'RULE', 'MANUAL')),
    flags_json      TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(flags_json) AND json_type(flags_json) = 'array'),
    method_details_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(method_details_json)),
    range_note      TEXT    NOT NULL DEFAULT '',
    explanation     TEXT    NOT NULL CHECK (length(trim(explanation)) > 0),
    PRIMARY KEY (run_id, variant_id),
    CHECK ((status = 'NO_DATA') = (selection_mode IS NULL))
) STRICT;
CREATE INDEX idx_forecast_variant_variant ON forecast_variant(variant_id);

-- Snapshot of the exact monthly series used (input reference for reproducibility).
CREATE TABLE forecast_input (
    run_id     INTEGER NOT NULL REFERENCES forecast_run(id) ON DELETE CASCADE,
    variant_id INTEGER NOT NULL REFERENCES variant(id)      ON DELETE RESTRICT,
    month      TEXT    NOT NULL CHECK (length(month) = 7 AND date(month || '-01') IS month || '-01'),
    quantity   REAL    NOT NULL CHECK (quantity >= 0),
    origin     TEXT    NOT NULL CHECK (origin IN ('RECORDED', 'ASSUMED_ZERO', 'CLIPPED')),
    source     TEXT    NOT NULL CHECK (source IN ('MONTHLY_TOTAL', 'TRANSACTIONS', 'NONE')),
    PRIMARY KEY (run_id, variant_id, month)
) STRICT;

ALTER TABLE forecast_evaluation ADD COLUMN n_errors INTEGER NOT NULL DEFAULT 0 CHECK (n_errors >= 0);
ALTER TABLE forecast_evaluation ADD COLUMN skill_vs_naive REAL;

-- forecast_result rebuilt so the range can be ABSENT (NULL) when it cannot be justified,
-- instead of a fake zero-width range. Nothing references this table, so a rebuild is safe.
CREATE TABLE forecast_result_new (
    run_id       INTEGER NOT NULL REFERENCES forecast_run(id) ON DELETE CASCADE,
    variant_id   INTEGER NOT NULL REFERENCES variant(id)      ON DELETE RESTRICT,
    target_month TEXT    NOT NULL CHECK (length(target_month) = 7 AND date(target_month || '-01') IS target_month || '-01'),
    forecast_qty REAL    NOT NULL CHECK (forecast_qty >= 0),
    range_low    REAL,
    range_high   REAL,
    PRIMARY KEY (run_id, variant_id, target_month),
    CHECK ((range_low IS NULL) = (range_high IS NULL)),
    CHECK (range_low IS NULL OR (range_low >= 0 AND range_low <= forecast_qty AND forecast_qty <= range_high))
) STRICT;
INSERT INTO forecast_result_new (run_id, variant_id, target_month, forecast_qty, range_low, range_high)
    SELECT run_id, variant_id, target_month, forecast_qty, lower_qty, upper_qty FROM forecast_result;
DROP TABLE forecast_result;
ALTER TABLE forecast_result_new RENAME TO forecast_result;
CREATE INDEX idx_result_variant ON forecast_result(variant_id);

-- Saved runs are records of what was predicted at the time: never edited.
CREATE TRIGGER forecast_run_no_update BEFORE UPDATE ON forecast_run
BEGIN SELECT RAISE(ABORT, 'forecast runs are immutable; create a new run'); END;
CREATE TRIGGER forecast_variant_no_update BEFORE UPDATE ON forecast_variant
BEGIN SELECT RAISE(ABORT, 'forecast runs are immutable; create a new run'); END;
CREATE TRIGGER forecast_input_no_update BEFORE UPDATE ON forecast_input
BEGIN SELECT RAISE(ABORT, 'forecast runs are immutable; create a new run'); END;
CREATE TRIGGER forecast_result_no_update BEFORE UPDATE ON forecast_result
BEGIN SELECT RAISE(ABORT, 'forecast runs are immutable; create a new run'); END;
CREATE TRIGGER forecast_evaluation_no_update BEFORE UPDATE ON forecast_evaluation
BEGIN SELECT RAISE(ABORT, 'forecast runs are immutable; create a new run'); END;
