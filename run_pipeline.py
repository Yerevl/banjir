"""Read the latest simulated sensor alarm from Supabase."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")


def build_alarm_result(row: dict) -> dict:
    alarm = row["local_alarm_triggered"]
    recorded_at = row["recorded_at"]
    received_at = row["received_at"]
    label = str(row["data_label"])
    return {
        "source": "simulated_telemetry",
        "telemetry_id": int(row["id"]),
        "status": (
            "UNKNOWN" if alarm is None else "ALARM" if alarm else "NO_ALARM"
        ),
        "local_alarm_triggered": alarm,
        "water_level_cm": float(row["water_level_cm"]),
        "battery_pct": (
            float(row["battery_pct"]) if row["battery_pct"] is not None else None
        ),
        "data_label": label,
        "is_simulated": label.upper() == "SIMULASI",
        "recorded_at": recorded_at.isoformat(),
        "received_at": received_at.isoformat() if received_at else None,
        "latest_timestamp_utc": (received_at or recorded_at).isoformat(),
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run() -> dict:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set in the environment or .env file.")

    with psycopg2.connect(DATABASE_URL) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, water_level_cm, battery_pct, local_alarm_triggered,
                       data_label, recorded_at, received_at
                FROM public.simulated_telemetry
                ORDER BY COALESCE(received_at, recorded_at) DESC, id DESC
                LIMIT 1
                """
            )
            row = cur.fetchone()

        if row is None:
            raise RuntimeError("No rows found in public.simulated_telemetry.")

        result = build_alarm_result(row)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.simulated_alert_results (
                    telemetry_id, alert_status, local_alarm_triggered,
                    water_level_cm, battery_pct, data_label,
                    source_recorded_at, source_received_at, evaluated_at_utc
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (telemetry_id) DO UPDATE SET
                    alert_status = EXCLUDED.alert_status,
                    local_alarm_triggered = EXCLUDED.local_alarm_triggered,
                    water_level_cm = EXCLUDED.water_level_cm,
                    battery_pct = EXCLUDED.battery_pct,
                    data_label = EXCLUDED.data_label,
                    source_recorded_at = EXCLUDED.source_recorded_at,
                    source_received_at = EXCLUDED.source_received_at,
                    evaluated_at_utc = EXCLUDED.evaluated_at_utc
                """,
                (
                    result["telemetry_id"],
                    result["status"],
                    result["local_alarm_triggered"],
                    result["water_level_cm"],
                    result["battery_pct"],
                    result["data_label"],
                    row["recorded_at"],
                    row["received_at"],
                    result["checked_at_utc"],
                ),
            )
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
