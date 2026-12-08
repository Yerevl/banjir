BEGIN;

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS public.external_api_observations (
    id BIGSERIAL PRIMARY KEY,
    record_type TEXT NOT NULL DEFAULT 'observation',
    source_api TEXT NOT NULL DEFAULT 'Manual water-level calibration',
    location_name TEXT NOT NULL,
    observed_at TIMESTAMPTZ,
    river_discharge_m3s DOUBLE PRECISION,
    rainfall_mm DOUBLE PRECISION,
    forecast_horizon_days INTEGER NOT NULL DEFAULT 0,
    estimated_water_level_m DOUBLE PRECISION,
    water_level_estimate_method TEXT,
    calibration_water_level_m DOUBLE PRECISION,
    geom geometry(Point, 4326)
);

ALTER TABLE public.external_api_observations
    ADD COLUMN IF NOT EXISTS record_type TEXT NOT NULL DEFAULT 'observation',
    ADD COLUMN IF NOT EXISTS estimated_water_level_m DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS water_level_estimate_method TEXT,
    ADD COLUMN IF NOT EXISTS calibration_water_level_m DOUBLE PRECISION;

ALTER TABLE public.external_api_observations
    ALTER COLUMN source_api SET DEFAULT 'Manual water-level calibration',
    ALTER COLUMN observed_at DROP NOT NULL,
    ALTER COLUMN observed_at DROP DEFAULT,
    ALTER COLUMN forecast_horizon_days SET DEFAULT 0,
    ALTER COLUMN geom DROP NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.external_api_observations'::regclass
          AND conname = 'external_api_observations_record_type_check'
    ) THEN
        ALTER TABLE public.external_api_observations
            ADD CONSTRAINT external_api_observations_record_type_check
            CHECK (record_type IN ('observation', 'calibration'));
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.external_api_observations'::regclass
          AND conname = 'external_api_observations_record_shape_check'
    ) THEN
        ALTER TABLE public.external_api_observations
            ADD CONSTRAINT external_api_observations_record_shape_check
            CHECK (
                (record_type = 'observation'
                    AND observed_at IS NOT NULL
                    AND calibration_water_level_m IS NULL)
                OR
                (record_type = 'calibration'
                    AND river_discharge_m3s IS NOT NULL
                    AND calibration_water_level_m IS NOT NULL
                    AND rainfall_mm IS NULL
                    AND estimated_water_level_m IS NULL
                    AND water_level_estimate_method IS NULL)
            );
    END IF;
END $$;

DROP INDEX IF EXISTS public.uq_external_api_observations_source_location_time;

CREATE UNIQUE INDEX uq_external_api_observations_source_location_time
    ON public.external_api_observations (source_api, location_name, observed_at)
    WHERE record_type = 'observation';

CREATE UNIQUE INDEX IF NOT EXISTS uq_external_api_calibration_discharge_location
    ON public.external_api_observations (location_name, river_discharge_m3s)
    WHERE record_type = 'calibration';

CREATE INDEX IF NOT EXISTS idx_external_api_observations_geom
    ON public.external_api_observations USING GIST (geom);

DO $$
BEGIN
    IF to_regclass('public.external_api_water_level_calibration_points') IS NOT NULL THEN
        EXECUTE $migration$
            INSERT INTO public.external_api_observations (
                record_type, source_api, location_name,
                river_discharge_m3s, forecast_horizon_days,
                calibration_water_level_m
            )
            SELECT
                'calibration', 'Manual water-level calibration',
                location_name, river_discharge_m3s, 0, water_level_m
            FROM public.external_api_water_level_calibration_points
            ON CONFLICT (location_name, river_discharge_m3s)
                WHERE record_type = 'calibration'
            DO UPDATE SET
                calibration_water_level_m = EXCLUDED.calibration_water_level_m;

            DROP TABLE public.external_api_water_level_calibration_points;
        $migration$;
    END IF;
END $$;

COMMIT;
