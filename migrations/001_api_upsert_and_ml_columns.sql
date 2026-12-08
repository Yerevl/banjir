BEGIN;

DELETE FROM external_api_observations a
USING external_api_observations b
WHERE a.ctid < b.ctid
  AND a.source_api = b.source_api
  AND a.location_name = b.location_name
  AND a.observed_at = b.observed_at;

CREATE UNIQUE INDEX IF NOT EXISTS uq_external_api_observations_source_location_time
    ON external_api_observations (source_api, location_name, observed_at);

ALTER TABLE ml_predictions
    ADD COLUMN IF NOT EXISTS run_id TEXT,
    ADD COLUMN IF NOT EXISTS reference_date DATE,
    ADD COLUMN IF NOT EXISTS generated_at_utc TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS calibrated_probability DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS threshold_used DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS current_discharge_m3s DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS forecast_max_3d_m3s DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS discharge_threshold_m3s DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS alert_tier VARCHAR(20),
    ADD COLUMN IF NOT EXISTS selected_calibration VARCHAR(100),
    ADD COLUMN IF NOT EXISTS forecast_source TEXT,
    ADD COLUMN IF NOT EXISTS critical_trend BOOLEAN,
    ADD COLUMN IF NOT EXISTS valid_until TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS notes TEXT;

DO $$
DECLARE
    check_constraint RECORD;
BEGIN
    FOR check_constraint IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'ml_predictions'::regclass
          AND contype = 'c'
          AND pg_get_constraintdef(oid) ILIKE '%predicted_alert_level%'
    LOOP
        EXECUTE format(
            'ALTER TABLE ml_predictions DROP CONSTRAINT %I',
            check_constraint.conname
        );
    END LOOP;

    ALTER TABLE ml_predictions
        ADD CONSTRAINT ml_predictions_predicted_alert_level_check
        CHECK (predicted_alert_level IN ('NORMAL', 'WASPADA', 'SIAGA', 'AWAS'));
END $$;

CREATE INDEX IF NOT EXISTS idx_ml_predictions_reference_date
    ON ml_predictions (reference_date);

COMMIT;
