-- Forecast inputs may now be estimated by Newton interpolation (a missing month between two recorded
-- months). SQLite cannot change a CHECK constraint in place, so the snapshot table is rebuilt with
-- 'INTERPOLATED' allowed; existing rows are copied unchanged. Nothing references forecast_input.
CREATE TABLE forecast_input_new (
    run_id     INTEGER NOT NULL REFERENCES forecast_run(id) ON DELETE CASCADE,
    variant_id INTEGER NOT NULL REFERENCES variant(id)      ON DELETE RESTRICT,
    month      TEXT    NOT NULL CHECK (length(month) = 7 AND date(month || '-01') IS month || '-01'),
    quantity   REAL    NOT NULL CHECK (quantity >= 0),
    origin     TEXT    NOT NULL CHECK (origin IN ('RECORDED', 'INTERPOLATED', 'ASSUMED_ZERO', 'CLIPPED')),
    source     TEXT    NOT NULL CHECK (source IN ('MONTHLY_TOTAL', 'TRANSACTIONS', 'NONE')),
    PRIMARY KEY (run_id, variant_id, month)
) STRICT;
INSERT INTO forecast_input_new (run_id, variant_id, month, quantity, origin, source)
    SELECT run_id, variant_id, month, quantity, origin, source FROM forecast_input;
DROP TABLE forecast_input;
ALTER TABLE forecast_input_new RENAME TO forecast_input;
-- Dropping the old table dropped its trigger: saved runs stay immutable.
CREATE TRIGGER forecast_input_no_update BEFORE UPDATE ON forecast_input
BEGIN SELECT RAISE(ABORT, 'forecast runs are immutable; create a new run'); END;
