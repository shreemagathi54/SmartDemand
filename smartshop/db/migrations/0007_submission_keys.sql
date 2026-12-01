-- Phase 9 (D-063): protect forecast runs and purchase plans against duplicate submissions
-- (a double-clicked button or a browser retry). Same pattern as 0003/0004: an optional one-time key
-- per form submission; a second request with the same key returns the first result instead of a copy.
ALTER TABLE forecast_run ADD COLUMN submission_key TEXT;
CREATE UNIQUE INDEX uq_forecast_run_submission ON forecast_run(submission_key) WHERE submission_key IS NOT NULL;

ALTER TABLE recommendation_run ADD COLUMN submission_key TEXT;
CREATE UNIQUE INDEX uq_recommendation_run_submission ON recommendation_run(submission_key) WHERE submission_key IS NOT NULL;
