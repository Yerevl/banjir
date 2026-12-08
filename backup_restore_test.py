import os
import json
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")
BACKUP_FILE = "backup_pontianak_ews.json"

TABLES = [
    "admin_boundaries",
    "flood_zones",
    "external_api_observations",
    "simulated_telemetry",
    "ml_predictions"
]

def run_backup_and_restore():
    conn = psycopg2.connect(DATABASE_URL)
    cur = conn.cursor(cursor_factory=RealDictCursor)

    # 1. BACKUP: Export all tables (converting geometry to WKT text so JSON is portable)
    backup_payload = {
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "tables": {}
    }

    print("=== STEP 1: EXPORTING BACKUP ===")
    for table in TABLES:
        if table in ["admin_boundaries", "flood_zones", "external_api_observations", "simulated_telemetry"]:
            cur.execute(f"SELECT *, ST_AsText(geom) AS geom_wkt FROM {table};")
        else:
            cur.execute(f"SELECT * FROM {table};")
        rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            r.pop("geom", None)  # Drop raw binary WKB; keep clean WKT
        backup_payload["tables"][table] = rows
        print(f"  -> {table}: {len(rows)} rows backed up")

    with open(BACKUP_FILE, "w", encoding="utf-8") as f:
        json.dump(backup_payload, f, default=str, indent=2)
    print(f"Saved local backup copy to: {os.path.abspath(BACKUP_FILE)}\n")

    # 2. RESTORE TEST: Create temporary table, restore external_api_observations, verify count
    print("=== STEP 2: RUNNING RESTORE VERIFICATION TEST ===")
    with open(BACKUP_FILE, "r", encoding="utf-8") as f:
        restored_data = json.load(f)

    api_rows = restored_data["tables"]["external_api_observations"]
    cur.execute("DROP TABLE IF EXISTS restore_verification_test;")
    cur.execute("""
        CREATE TABLE restore_verification_test (
            id BIGINT,
            record_type TEXT,
            source_api VARCHAR(100),
            location_name VARCHAR(150),
            observed_at TIMESTAMPTZ,
            river_discharge_m3s DOUBLE PRECISION,
            rainfall_mm DOUBLE PRECISION,
            forecast_horizon_days INTEGER,
            estimated_water_level_m DOUBLE PRECISION,
            water_level_estimate_method TEXT,
            calibration_water_level_m DOUBLE PRECISION,
            geom GEOMETRY(Point, 4326)
        );
    """)

    for row in api_rows:
        cur.execute("""
            INSERT INTO restore_verification_test (
                id, record_type, source_api, location_name, observed_at,
                river_discharge_m3s, rainfall_mm, forecast_horizon_days,
                estimated_water_level_m, water_level_estimate_method,
                calibration_water_level_m, geom
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                ST_GeomFromText(%s, 4326)
            );
        """, (
            row["id"], row["record_type"], row["source_api"],
            row["location_name"], row["observed_at"],
            row["river_discharge_m3s"], row["rainfall_mm"],
            row["forecast_horizon_days"], row["estimated_water_level_m"],
            row["water_level_estimate_method"], row["calibration_water_level_m"],
            row["geom_wkt"]
        ))

    cur.execute("SELECT COUNT(*) AS cnt FROM restore_verification_test;")
    verified_count = cur.fetchone()["cnt"]
    assert verified_count == len(api_rows), "Row count mismatch!"
    print(f"  -> Restored {verified_count}/{len(api_rows)} rows into 'restore_verification_test' with valid SRID 4326 geometry.")

    # Clean up test table
    cur.execute("DROP TABLE restore_verification_test;")
    conn.commit()
    cur.close()
    conn.close()
    print("=== RESTORE TEST PASSED & CLEANED UP ===")

if __name__ == "__main__":
    run_backup_and_restore()