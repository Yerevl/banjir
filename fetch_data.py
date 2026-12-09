import argparse
import os
import requests
import psycopg2
from datetime import date, datetime, timedelta, timezone
from dotenv import load_dotenv
from psycopg2.extras import execute_values

from water_level import estimate_water_level_m, normalize_calibration_points

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
LOCATIONS = (
    ("Sungai Kapuas - Sintang", 0.0667, 111.5),
    ("Kapuas Kanan Hulu", 0.05550, 111.46083),
    ("Nanga Sepauk", 0.06249, 111.18272),
    ("Tanjung Perada", 0.04875, 111.29939),
)
FLOOD_SOURCE_API = "Open-Meteo Flood (GloFAS)"
LEVEL_ESTIMATE_METHOD = "piecewise_linear_calibration"


def _location_params():
    return {
        "latitude": ",".join(str(latitude) for _, latitude, _ in LOCATIONS),
        "longitude": ",".join(str(longitude) for _, _, longitude in LOCATIONS),
    }


def _records_from_daily(
    data, source_api, value_key, value_field, today_utc,
    location_name, latitude, longitude
):
    records = []
    for date_str, value in zip(data["time"], data[value_key]):
        if value is None:
            continue
        obs_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        records.append({
            "source_api": source_api,
            "location_name": location_name,
            "latitude": latitude,
            "longitude": longitude,
            "observed_at": f"{date_str}T00:00:00+00:00",
            value_field: float(value),
            "river_discharge_m3s" if value_field == "rainfall_mm" else "rainfall_mm": None,
            "forecast_horizon_days": max(0, (obs_date - today_utc).days)
        })
    return records


def _records_from_locations(
    responses, source_api, value_key, value_field, today_utc
):
    if not isinstance(responses, list) or len(responses) != len(LOCATIONS):
        raise ValueError(
            f"Expected Open-Meteo data for {len(LOCATIONS)} locations."
        )

    records = []
    for location, response in zip(LOCATIONS, responses):
        location_name, latitude, longitude = location
        records.extend(
            _records_from_daily(
                response["daily"], source_api, value_key, value_field,
                today_utc, location_name, latitude, longitude
            )
        )
    return records


def fetch_open_meteo_flood():
    """Fetches daily river discharge for all locations from Open-Meteo GloFAS."""
    url = "https://flood-api.open-meteo.com/v1/flood"
    params = {
        **_location_params(),
        "daily": "river_discharge",
        "past_days": 2,
        "forecast_days": 4,
        "timezone": "UTC"
    }
    res = requests.get(url, params=params, timeout=15)
    res.raise_for_status()
    today_utc = datetime.now(timezone.utc).date()
    return _records_from_locations(
        res.json(), FLOOD_SOURCE_API, "river_discharge",
        "river_discharge_m3s", today_utc
    )

def fetch_open_meteo_weather():
    """Fetches daily rainfall for all locations from Open-Meteo Weather API."""
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        **_location_params(),
        "daily": "precipitation_sum",
        "past_days": 2,
        "forecast_days": 4,
        "timezone": "UTC"
    }
    res = requests.get(url, params=params, timeout=15)
    res.raise_for_status()
    today_utc = datetime.now(timezone.utc).date()
    return _records_from_locations(
        res.json(), "Open-Meteo Weather API", "precipitation_sum",
        "rainfall_mm", today_utc
    )


def fetch_historical_data(start_date="2018-01-01"):
    """Fetches daily historical discharge and rainfall for initial model training."""
    start = date.fromisoformat(start_date)
    if start < date(1984, 1, 1):
        raise ValueError("Historical GloFAS discharge data starts on 1984-01-01.")
    today = datetime.now(timezone.utc).date()
    flood_end = today - timedelta(days=1)
    rain_end = today - timedelta(days=5)
    if start > rain_end:
        raise ValueError("Historical start date must be at least five days in the past.")

    location_params = _location_params()
    flood_response = requests.get(
        "https://flood-api.open-meteo.com/v1/flood",
        params={
            **location_params,
            "daily": "river_discharge",
            "start_date": start.isoformat(),
            "end_date": flood_end.isoformat(),
            "timezone": "UTC"
        },
        timeout=30
    )
    flood_response.raise_for_status()
    rain_response = requests.get(
        "https://archive-api.open-meteo.com/v1/archive",
        params={
            **location_params,
            "daily": "precipitation_sum",
            "start_date": start.isoformat(),
            "end_date": rain_end.isoformat(),
            "timezone": "UTC"
        },
        timeout=30
    )
    rain_response.raise_for_status()
    return (
        _records_from_locations(
            flood_response.json(), FLOOD_SOURCE_API, "river_discharge",
            "river_discharge_m3s", today
        )
        + _records_from_locations(
            rain_response.json(), "Open-Meteo Weather API",
            "precipitation_sum", "rainfall_mm", today
        )
    )


def _load_calibration_points(cur):
    cur.execute(
        """
        SELECT location_name, river_discharge_m3s, calibration_water_level_m
        FROM public.external_api_observations
        WHERE record_type = 'calibration'
          AND river_discharge_m3s IS NOT NULL
          AND calibration_water_level_m IS NOT NULL
        ORDER BY location_name, river_discharge_m3s
        """
    )
    grouped = {}
    for location_name, discharge_m3s, water_level_m in cur.fetchall():
        grouped.setdefault(location_name, []).append(
            (float(discharge_m3s), float(water_level_m))
        )
    return {
        location_name: normalize_calibration_points(points)
        for location_name, points in grouped.items()
    }


def _estimate_record_water_level(record, calibration_points):
    if record["source_api"] != FLOOD_SOURCE_API:
        return None
    return estimate_water_level_m(
        record["river_discharge_m3s"],
        calibration_points.get(record["location_name"], ()),
    )


def recalculate_existing_water_levels():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set in the environment or .env file.")

    conn = psycopg2.connect(DATABASE_URL)
    update_sql = """
        UPDATE public.external_api_observations AS observations
        SET estimated_water_level_m = updates.estimated_water_level_m,
            water_level_estimate_method = updates.water_level_estimate_method
        FROM (VALUES %s) AS updates (
            estimated_water_level_m, water_level_estimate_method,
            source_api, location_name, observed_at
        )
        WHERE observations.record_type = 'observation'
          AND observations.source_api = updates.source_api
          AND observations.location_name = updates.location_name
          AND observations.observed_at = updates.observed_at;
    """
    updates = []
    estimated_count = 0

    try:
        with conn:
            with conn.cursor() as cur:
                calibration_points = _load_calibration_points(cur)
                cur.execute(
                    """
                    SELECT source_api, location_name, observed_at,
                           river_discharge_m3s
                    FROM public.external_api_observations
                    WHERE record_type = 'observation'
                      AND source_api = %s
                      AND river_discharge_m3s IS NOT NULL
                    """,
                    (FLOOD_SOURCE_API,),
                )
                observations = cur.fetchall()
                for source_api, location_name, observed_at, discharge_m3s in observations:
                    estimate = estimate_water_level_m(
                        float(discharge_m3s),
                        calibration_points.get(location_name, ()),
                    )
                    method = LEVEL_ESTIMATE_METHOD if estimate is not None else None
                    estimated_count += estimate is not None
                    updates.append(
                        (estimate, method, source_api, location_name, observed_at)
                    )

                if updates:
                    execute_values(
                        cur,
                        update_sql,
                        updates,
                        template="(%s::DOUBLE PRECISION, %s, %s, %s, %s)",
                    )
    finally:
        conn.close()
    return len(updates), estimated_count


def save_to_supabase(records):
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set in the environment or .env file.")
    conn = psycopg2.connect(DATABASE_URL)
    upsert_sql = """
        INSERT INTO public.external_api_observations (
            record_type, source_api, location_name, observed_at,
            river_discharge_m3s, rainfall_mm, forecast_horizon_days,
            estimated_water_level_m, water_level_estimate_method, geom
        )
        VALUES %s
        ON CONFLICT (source_api, location_name, observed_at)
        WHERE record_type = 'observation'
        DO UPDATE SET
            river_discharge_m3s = EXCLUDED.river_discharge_m3s,
            rainfall_mm = EXCLUDED.rainfall_mm,
            forecast_horizon_days = EXCLUDED.forecast_horizon_days,
            estimated_water_level_m = EXCLUDED.estimated_water_level_m,
            water_level_estimate_method = EXCLUDED.water_level_estimate_method,
            geom = EXCLUDED.geom;
    """

    try:
        with conn:
            with conn.cursor() as cur:
                calibration_points = _load_calibration_points(cur)
                values = []
                estimated_count = 0
                for record in records:
                    estimate = _estimate_record_water_level(
                        record, calibration_points
                    )
                    estimate_method = (
                        LEVEL_ESTIMATE_METHOD if estimate is not None else None
                    )
                    estimated_count += estimate is not None
                    values.append(
                        (
                            "observation",
                            record["source_api"],
                            record["location_name"],
                            record["observed_at"],
                            record["river_discharge_m3s"],
                            record["rainfall_mm"],
                            record["forecast_horizon_days"],
                            estimate,
                            estimate_method,
                            record["longitude"],
                            record["latitude"]
                        )
                    )
                if values:
                    execute_values(
                        cur,
                        upsert_sql,
                        values,
                        template=(
                            "(%s, %s, %s, %s, %s, %s, %s, %s, %s, "
                            "ST_SetSRID(ST_MakePoint(%s, %s), 4326))"
                        ),
                    )
    finally:
        conn.close()
    print(
        f"Success! Cached {len(records)} real-world observations in Supabase; "
        f"estimated levels for {estimated_count} records."
    )

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch Open-Meteo data into Supabase.")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Also backfill historical data (default start date: 2018-01-01)."
    )
    parser.add_argument("--start-date", default="2018-01-01")
    parser.add_argument(
        "--recalculate-water-levels",
        action="store_true",
        help="Recalculate stored level estimates using calibration points in Supabase."
    )
    args = parser.parse_args()

    if args.recalculate_water_levels:
        updated_count, estimated_count = recalculate_existing_water_levels()
        print(
            f"Recalculated {estimated_count} water-level estimates across "
            f"{updated_count} discharge observations."
        )
        if not args.backfill:
            raise SystemExit(0)

    records = []
    if args.backfill:
        print(f"Backfilling historical data from {args.start_date}...")
        records.extend(fetch_historical_data(args.start_date))
    print("Fetching recent river discharge & rainfall data for all four Sintang locations...")
    flood_data = fetch_open_meteo_flood()
    weather_data = fetch_open_meteo_weather()
    records.extend(flood_data + weather_data)
    save_to_supabase(records)