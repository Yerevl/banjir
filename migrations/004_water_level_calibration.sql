BEGIN;

ALTER TABLE public.external_api_observations
    ADD COLUMN IF NOT EXISTS estimated_water_level_m DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS water_level_estimate_method TEXT;

CREATE TABLE IF NOT EXISTS public.external_api_water_level_calibration_points (
    location_name TEXT NOT NULL,
    river_discharge_m3s NUMERIC(14, 3) NOT NULL
        CHECK (river_discharge_m3s >= 0),
    water_level_m NUMERIC(10, 3) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (location_name, river_discharge_m3s)
);

ALTER TABLE public.external_api_water_level_calibration_points
    ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.external_api_water_level_calibration_points
    FROM anon, authenticated;

COMMIT;
