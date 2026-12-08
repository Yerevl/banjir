import argparse
import os
import requests
import psycopg2
from datetime import date, datetime, timedelta, timezone
from dotenv import load_dotenv
from psycopg2.extras import execute_values

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
LAT = -0.026
LON = 109.342
LOCATION_NAME = "Sungai Kapuas - Pontianak"


def _records_from_daily(data, source_api, value_key, value_field, today_utc):
    records = []
    for date_str, value in zip(data["time"], data[value_key]):
        if value is None:
            continue
        obs_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        records.append({
            "source_api": source_api,
            "location_name": LOCATION_NAME,
            "observed_at": f"{date_str}T00:00:00+00:00",
            value_field: float(value),
            "river_discharge_m3s" if value_field == "rainfall_mm" else "rainfall_mm": None,
            "forecast_horizon_days": max(0, (obs_date - today_utc).days)
        })
    return records


def fetch_open_meteo_flood():
    """Fetches daily river discharge (past 2 days + 3-day forecast) from Open-Meteo GloFAS."""
    url = "https://flood-api.open-meteo.com/v1/flood"
    params = {
        "latitude": LAT,
        "longitude": LON,
        "daily": "river_discharge",
        "past_days": 2,
        "forecast_days": 4,
        "timezone": "UTC"
    }
    res = requests.get(url, params=params, timeout=15)
    res.raise_for_status()
    data = res.json()["daily"]
    today_utc = datetime.now(timezone.utc).date()
    return _records_from_daily(
        data, "Open-Meteo Flood (GloFAS)", "river_discharge",
        "river_discharge_m3s", today_utc
    )

def fetch_open_meteo_weather():
    """Fetches daily rainfall (past 2 days + 3-day forecast) from Open-Meteo Weather API."""
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": LAT,
        "longitude": LON,
        "daily": "precipitation_sum",
        "past_days": 2,
        "forecast_days": 4,
        "timezone": "UTC"
    }
    res = requests.get(url, params=params, timeout=15)
    res.raise_for_status()
    data = res.json()["daily"]
    today_utc = datetime.now(timezone.utc).date()
    return _records_from_daily(
        data, "Open-Meteo Weather API", "precipitation_sum",
        "rainfall_mm", today_utc
    )


def fetch_historical_data(start_date="2018-01-01"):
    """Fetches daily historical discharge and rainfall for initial model training."""
    start = date.fromisoformat(start_date)
    today = datetime.now(timezone.utc).date()
    flood_end = today - timedelta(days=1)
    rain_end = today - timedelta(days=5)
    if start > rain_end:
        raise ValueError("Historical start date must be at least five days in the past.")

    flood_response = requests.get(
        "https://flood-api.open-meteo.com/v1/flood",
        params={
            "latitude": LAT,
            "longitude": LON,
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
            "latitude": LAT,
            "longitude": LON,
            "daily": "precipitation_sum",
            "start_date": start.isoformat(),
            "end_date": rain_end.isoformat(),
            "timezone": "UTC"
        },
        timeout=30
    )
    rain_response.raise_for_status()
    return (
        _records_from_daily(
            flood_response.json()["daily"], "Open-Meteo Flood (GloFAS)",
            "river_discharge", "river_discharge_m3s", today
        )
        + _records_from_daily(
            rain_response.json()["daily"], "Open-Meteo Weather API",
            "precipitation_sum", "rainfall_mm", today
        )
    )

def save_to_supabase(records):
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set in the environment or .env file.")
    conn = psycopg2.connect(DATABASE_URL)
    upsert_sql = """
        INSERT INTO external_api_observations (
            source_api, location_name, observed_at,
            river_discharge_m3s, rainfall_mm, forecast_horizon_days, geom
        )
        VALUES %s
        ON CONFLICT (source_api, location_name, observed_at) DO UPDATE SET
            river_discharge_m3s = EXCLUDED.river_discharge_m3s,
            rainfall_mm = EXCLUDED.rainfall_mm,
            forecast_horizon_days = EXCLUDED.forecast_horizon_days,
            geom = EXCLUDED.geom;
    """

    try:
        with conn:
            with conn.cursor() as cur:
                values = [
                    (
                        r["source_api"],
                        r["location_name"],
                        r["observed_at"],
                        r["river_discharge_m3s"],
                        r["rainfall_mm"],
                        r["forecast_horizon_days"],
                        LON,
                        LAT
                    )
                    for r in records
                ]
                execute_values(
                    cur,
                    upsert_sql,
                    values,
                    template=(
                        "(%s, %s, %s, %s, %s, %s, "
                        "ST_SetSRID(ST_MakePoint(%s, %s), 4326))"
                    ),
                )
    finally:
        conn.close()
    print(f"Success! Cached {len(records)} real-world observations in Supabase.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch Open-Meteo data into Supabase.")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Also backfill historical data (default start date: 2018-01-01)."
    )
    parser.add_argument("--start-date", default="2018-01-01")
    args = parser.parse_args()

    records = []
    if args.backfill:
        print(f"Backfilling historical data from {args.start_date}...")
        records.extend(fetch_historical_data(args.start_date))
    print("Fetching recent river discharge & rainfall data for Pontianak...")
    flood_data = fetch_open_meteo_flood()
    weather_data = fetch_open_meteo_weather()
    records.extend(flood_data + weather_data)
    save_to_supabase(records)