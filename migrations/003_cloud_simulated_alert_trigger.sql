BEGIN;

CREATE OR REPLACE FUNCTION public.process_simulated_telemetry_alert()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    INSERT INTO public.simulated_alert_results (
        telemetry_id,
        alert_status,
        local_alarm_triggered,
        water_level_cm,
        battery_pct,
        data_label,
        source_recorded_at,
        source_received_at,
        evaluated_at_utc
    )
    VALUES (
        NEW.id,
        CASE
            WHEN NEW.local_alarm_triggered IS TRUE THEN 'ALARM'
            WHEN NEW.local_alarm_triggered IS FALSE THEN 'NO_ALARM'
            ELSE 'UNKNOWN'
        END,
        NEW.local_alarm_triggered,
        NEW.water_level_cm,
        NEW.battery_pct,
        NEW.data_label,
        NEW.recorded_at,
        NEW.received_at,
        CURRENT_TIMESTAMP
    )
    ON CONFLICT (telemetry_id) DO UPDATE SET
        alert_status = EXCLUDED.alert_status,
        local_alarm_triggered = EXCLUDED.local_alarm_triggered,
        water_level_cm = EXCLUDED.water_level_cm,
        battery_pct = EXCLUDED.battery_pct,
        data_label = EXCLUDED.data_label,
        source_recorded_at = EXCLUDED.source_recorded_at,
        source_received_at = EXCLUDED.source_received_at,
        evaluated_at_utc = EXCLUDED.evaluated_at_utc;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_simulated_telemetry_alert
    ON public.simulated_telemetry;

CREATE TRIGGER trg_simulated_telemetry_alert
AFTER INSERT OR UPDATE ON public.simulated_telemetry
FOR EACH ROW
EXECUTE FUNCTION public.process_simulated_telemetry_alert();

INSERT INTO public.simulated_alert_results (
    telemetry_id,
    alert_status,
    local_alarm_triggered,
    water_level_cm,
    battery_pct,
    data_label,
    source_recorded_at,
    source_received_at,
    evaluated_at_utc
)
SELECT
    telemetry.id,
    CASE
        WHEN telemetry.local_alarm_triggered IS TRUE THEN 'ALARM'
        WHEN telemetry.local_alarm_triggered IS FALSE THEN 'NO_ALARM'
        ELSE 'UNKNOWN'
    END,
    telemetry.local_alarm_triggered,
    telemetry.water_level_cm,
    telemetry.battery_pct,
    telemetry.data_label,
    telemetry.recorded_at,
    telemetry.received_at,
    CURRENT_TIMESTAMP
FROM public.simulated_telemetry AS telemetry
WHERE TRUE
ON CONFLICT (telemetry_id) DO UPDATE SET
    alert_status = EXCLUDED.alert_status,
    local_alarm_triggered = EXCLUDED.local_alarm_triggered,
    water_level_cm = EXCLUDED.water_level_cm,
    battery_pct = EXCLUDED.battery_pct,
    data_label = EXCLUDED.data_label,
    source_recorded_at = EXCLUDED.source_recorded_at,
    source_received_at = EXCLUDED.source_received_at,
    evaluated_at_utc = EXCLUDED.evaluated_at_utc;

COMMIT;
