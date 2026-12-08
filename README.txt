## Flood Early Warning System (EWS) — Pontianak Database & Data Engineering Handover

This document summarizes the live database architecture, spatial setup, automated API ingestion pipeline, verified PostGIS queries, and disaster recovery workflow built for the **Pontianak Flood Early Warning System** (Track A).

---

### 1. System Architecture & Geographic Standards

* **Database Engine:** PostgreSQL with the **PostGIS** spatial extension hosted on **Supabase** (Project Ref: `xkcwunxmhycrtusxxcdr`).
* **Coordinate Reference System (CRS):** **EPSG:4326 (WGS 84)** enforced across all geometry columns (`POINT` and `MULTIPOLYGON`) with spatial `GiST` indexes attached.
* **Timezone Standard:** All timestamps are stored strictly in **UTC (`TIMESTAMPTZ`)**; frontend dashboards must convert timestamps to **WIB (UTC+7)** at display time.
* **Reference Anchor Point:** Sungai Kapuas / Jembatan Kapuas 1 area in Pontianak (`Latitude: -0.026`, `Longitude: 109.342`).

---

### 2. Database Schema (`public` schema)

| Table Name | Role / Owner | Key Columns & Types | Purpose |
| --- | --- | --- | --- |
| **`admin_boundaries`** | Database (Completed) | `id`, `kode_wilayah`, `nama_desa`, `nama_kecamatan`, `nama_kabupaten`, `geom` (`MultiPolygon, 4326`) | Static administrative boundaries covering Tambelan Sampit, Benua Melayu Darat, and Siantan Hulu. |
| **`flood_zones`** | Database (Completed) | `id`, `zone_name`, `risk_level`, `source_attribution`, `geom` (`MultiPolygon, 4326`) | Simulated flood inundation polygon along the Kapuas riverbank overlapping Tambelan Sampit and Benua Melayu Darat. |
| **`external_api_observations`** | Database (Completed) | `id`, `record_type`, `source_api`, `location_name`, `observed_at`, `river_discharge_m3s`, `rainfall_mm`, `estimated_water_level_m`, `calibration_water_level_m`, `water_level_estimate_method`, `forecast_horizon_days`, `geom` | One table for Open-Meteo observations and manually entered calibration pairs; `record_type` distinguishes them. |
| **`simulated_telemetry`** | IoT / Simulation Team | `msg_id` (UUID), `node_id`, `water_level_cm`, `battery_pct`, `local_alarm_triggered`, `data_label` (`'SIMULASI'`), `recorded_at` (`TIMESTAMPTZ`), `geom` (`Point, 4326`) | Stores simulated water-level sensor packets ingested via MQTT/gateway with UUID deduplication. |
| **`ml_predictions`** | Machine Learning Team | `id`, `target_date` (`DATE`), `horizon_days` (`3`), `location_name`, `flood_probability`, `predicted_alert_level` (`'NORMAL'`, `'WASPADA'`, `'SIAGA'`), `model_version` | Stores 3-day ahead flood probability forecasts generated from historical river/rainfall data. |

---

### 3. Local Data Engineering Workspace (`C:\Tools\banjir`)

All data ingestion, spatial verification, and backup scripts are organized locally under `C:\Tools\banjir`:

* **`fetch_data.py`:** Connects to Supabase via `psycopg2` and queries two live open APIs at `-0.026, 109.342` (past 2 days + 3-day forecast in UTC):
1. **Open-Meteo Flood API (GloFAS):** Fetches daily Kapuas river discharge (`river_discharge_m3s`).
2. **Open-Meteo Weather API:** Fetches daily Pontianak rainfall (`precipitation_sum` in `mm`).


* `fetch_data.py` uses an idempotent upsert, preserving historical rows while refreshing matching dates. Run `migrations/005_recreate_combined_observations.sql` in the Supabase SQL Editor to recreate the combined observations/calibration table. It also migrates calibration points from the old separate table if that table still exists.

* **Estimated water level:** Open-Meteo does not return water level. Add one row per calibration pair directly in `external_api_observations`, setting `record_type` to `calibration`, `location_name`, `river_discharge_m3s`, and `calibration_water_level_m`. `source_api` defaults to `Manual water-level calibration`; leave `observed_at` and `geom` empty for calibration rows. Use at least two measured pairs per station, with discharge in m³/s and level in meters. The fetcher stores Open-Meteo rows as `record_type = 'observation'` and interpolates only within the calibration range; missing or out-of-range calibration leaves `estimated_water_level_m` `NULL`. These are estimates based on modeled discharge, not observed water levels. After adding or changing calibration rows, run **Fetch Open-Meteo data** from Actions with **Recalculate stored level estimates** checked.

* **Automatic Open-Meteo ingestion:** `.github/workflows/openmeteo-fetch.yml` checks every five minutes and runs `python fetch_data.py` only when the repository Actions variable `OPENMETEO_AUTOFETCH_ENABLED` is set to `true`. Toggle it at **Settings → Secrets and variables → Actions → Variables** (`true` to enable, `false` to disable). Add the `DATABASE_URL` repository Actions secret for the Supabase connection. Scheduled runs fetch recent data only. To add historical records, manually run the workflow with **Backfill historical Open-Meteo data** checked; the default start date is `2018-01-01` (GloFAS discharge history is available from `1984-01-01`). The backfill includes daily discharge and rainfall and also refreshes recent data. **Recalculate stored water-level estimates** is a separate option that recalculates existing rows without fetching. GitHub may delay scheduled runs, so this is not an exact-timing guarantee. The workflow does not train the model.

* `train_model.py` backfills daily GloFAS discharge and ERA5 rainfall from 2018, stores them in `external_api_observations`, and trains a Pontianak-specific 3-day high-discharge model with a time-ordered test split.

* **Active simulated-alarm path:** Applying `migrations/003_cloud_simulated_alert_trigger.sql` backfills existing `simulated_telemetry` rows and installs a Supabase trigger. The trigger maps each inserted or updated row's `local_alarm_triggered` value to `ALARM`, `NO_ALARM`, or `UNKNOWN`, and upserts the result into `simulated_alert_results`. Processing then runs in Supabase without the local Python scheduler.

* **Manual/reconciliation path:** `run_pipeline.py` reads the latest telemetry row and writes its direct alarm status. It can be run on demand but is not required after the database trigger is installed.

* **Optional API-model path:** `fetch_data.py` and `train_model.py` still support the separate experimental GloFAS/rainfall model. That model is not used by the simulated-alarm trigger.


* **`backup_restore_test.py`:** Implements the **3-2-1 backup policy** and automated restore verification:
* Exports all 5 tables into a portable JSON file (`backup_pontianak_ews.json`) with PostGIS geometries serialized as Well-Known Text (`ST_AsText`).
* Creates a temporary PostGIS table (`restore_verification_test`), restores backed-up API records with `SRID 4326` geometry, asserts row-count integrity, and drops the temporary table.


* **`spatial_queries.sql`:** Contains the three verified PostGIS queries ready for dashboard integration.
* **`.env` & `.gitignore`:** Credentials (`DATABASE_URL` using the Supabase Session Pooler URI) are isolated in `.env` and excluded from version control alongside `__pycache__/` and `.pyc` files.

---

### 4. Verified PostGIS Spatial Queries (Ready for Dashboard Integration)

1. **Intersection Analysis (`ST_Intersects`) — Identify Affected Sub-Districts:**
```sql
SELECT a.kode_wilayah, a.nama_desa, a.nama_kecamatan, f.zone_name, f.risk_level
FROM admin_boundaries a
JOIN flood_zones f ON ST_Intersects(a.geom, f.geom);

```


*Result:* Returns **Kelurahan Tambelan Sampit** and **Kelurahan Benua Melayu Darat** while excluding Siantan Hulu.
2. **Warning Perimeter (`ST_Buffer`) — 500m Radius Around Kapuas Monitoring Point:**
```sql
SELECT location_name, river_discharge_m3s,
       ST_AsGeoJSON(ST_Buffer(geom::geography, 500)::geometry) AS warning_buffer_geojson
FROM external_api_observations
WHERE record_type = 'observation'
  AND river_discharge_m3s IS NOT NULL
LIMIT 1;

```


*Result:* Outputs a metric-accurate GeoJSON polygon circle for direct map rendering.
3. **Proximity Search (`ST_DWithin`) — Sub-Districts Within 2 km of Monitoring Point:**
```sql
SELECT DISTINCT a.nama_desa, a.nama_kecamatan,
       ROUND(ST_Distance(a.geom::geography, e.geom::geography)::numeric, 2) AS distance_meters
FROM admin_boundaries a
CROSS JOIN (
    SELECT geom FROM external_api_observations
    WHERE record_type = 'observation' AND geom IS NOT NULL
    LIMIT 1
) e
WHERE ST_DWithin(a.geom::geography, e.geom::geography, 2000)
ORDER BY distance_meters ASC;

```


*Result:* Returns Benua Melayu Darat (`221.15 m`), Tambelan Sampit (`333.96 m`), and Siantan Hulu (`1216.32 m`).

---

### 5. Remaining Integration & Handover Steps

1. **Cloud alarm processing:** Apply `migrations/002_simulated_alert_results.sql` and `migrations/003_cloud_simulated_alert_trigger.sql` in Supabase SQL Editor. Migration 003 backfills existing telemetry rows and installs a trigger so each future insert/update creates or refreshes its result inside Supabase; no laptop scheduler is needed for processing.
2. **Telemetry source:** Keep the sensor gateway or simulator running somewhere that can send rows to Supabase. If the simulator is currently on a friend's laptop, it must be moved to a cloud worker/Edge Function or another always-on device before it can generate new rows while that laptop is off. This project does not include that simulator's source code.
3. **Manual status check:** Run `python run_pipeline.py` to print and upsert the latest telemetry alert on demand.
4. **Optional API-model setup:** To use the separate API-based model instead, install dependencies, apply `migrations/001_api_upsert_and_ml_columns.sql` in Supabase SQL Editor, then run `python train_model.py`. That model is not the active simulated-alarm path.
4. **Simulation Team:** Push simulated sensor telemetry into `simulated_telemetry` (tagged `'SIMULASI'` at `(-0.026, 109.342)`).
5. **Dashboard Team:** Query `simulated_alert_results` for processed alarm status and join to `simulated_telemetry` for source details. Query the other `public` tables as needed, and convert UTC timestamps to WIB.
6. **Final Disaster Recovery Run:** Once Simulation and ML data are populated, run `python backup_restore_test.py` one final time, save a copy of `backup_pontianak_ews.json` off-site (Google Drive/USB) to complete the 3-2-1 backup requirement, and capture the terminal output screenshot for the final report.

**Simulation limitation:** The active path reports the simulator's alarm flag as-is; it does not validate real flood conditions. Rows labeled `SIMULASI` are not real-world warnings.