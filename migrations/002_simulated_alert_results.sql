CREATE TABLE IF NOT EXISTS public.simulated_alert_results (
    telemetry_id BIGINT PRIMARY KEY,
    alert_status VARCHAR(16) NOT NULL
        CHECK (alert_status IN ('ALARM', 'NO_ALARM', 'UNKNOWN')),
    local_alarm_triggered BOOLEAN,
    water_level_cm DOUBLE PRECISION NOT NULL,
    battery_pct DOUBLE PRECISION,
    data_label VARCHAR(100) NOT NULL,
    source_recorded_at TIMESTAMPTZ NOT NULL,
    source_received_at TIMESTAMPTZ,
    evaluated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_simulated_alert_results_evaluated_at
    ON public.simulated_alert_results (evaluated_at_utc DESC);
