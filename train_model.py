"""Backfill Open-Meteo history and train the Pontianak high-discharge model."""
from __future__ import annotations

import json
import pickle
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from sklearn.calibration import CalibratedClassifierCV
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from fetch_data import DATABASE_URL, LOCATION_NAME, fetch_historical_data, save_to_supabase
from pontianak_model import FEATURE_COLS, HORIZON_DAYS, P_STAR, build_feature_frame

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "models" / "pontianak_flood_model.pkl"


def load_training_data() -> pd.DataFrame:
    records = fetch_historical_data()
    save_to_supabase(records)
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set in the environment or .env file.")

    query = """
        SELECT observed_at::date AS date,
               MAX(river_discharge_m3s) FILTER (
                   WHERE source_api = 'Open-Meteo Flood (GloFAS)'
               ) AS river_discharge_m3s,
               MAX(rainfall_mm) FILTER (
                   WHERE source_api = 'Open-Meteo Weather API'
               ) AS rainfall_mm
        FROM external_api_observations
        WHERE record_type = 'observation'
          AND location_name = %s
          AND forecast_horizon_days = 0
          AND source_api IN ('Open-Meteo Flood (GloFAS)', 'Open-Meteo Weather API')
        GROUP BY observed_at::date
        HAVING COUNT(*) FILTER (
            WHERE source_api = 'Open-Meteo Flood (GloFAS)'
              AND river_discharge_m3s IS NOT NULL
        ) > 0
        ORDER BY date;
    """
    with psycopg2.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(query, (LOCATION_NAME,))
            return pd.DataFrame(
                cur.fetchall(),
                columns=[description[0] for description in cur.description],
            )


def train() -> dict:
    daily = load_training_data()
    frame = build_feature_frame(daily)
    target_col = f"future_max_{HORIZON_DAYS}d"
    frame = frame.dropna(subset=["q_lag_0", target_col]).reset_index(drop=True)
    if len(frame) < 200:
        raise ValueError(
            f"Need at least 200 complete daily rows to train; found {len(frame)}."
        )

    split = int(len(frame) * 0.8)
    train_end = split - HORIZON_DAYS
    train_frame = frame.iloc[:train_end].copy()
    test_frame = frame.iloc[split:].copy()
    if train_end < 100 or len(test_frame) < 30:
        raise ValueError("Not enough rows after the time-ordered train/test split.")

    p90 = float(train_frame["q_lag_0"].quantile(0.90))
    p95 = float(train_frame["q_lag_0"].quantile(0.95))
    train_y = (train_frame[target_col] >= p90).astype(int)
    test_y = (test_frame[target_col] >= p90).astype(int)
    if train_y.nunique() != 2:
        raise ValueError("Training labels contain only one class; cannot train a classifier.")

    base_pipeline = make_pipeline(
        SimpleImputer(strategy="median"),
        StandardScaler(),
        LogisticRegression(max_iter=2000),
    )
    pipeline = CalibratedClassifierCV(
        base_pipeline,
        method="sigmoid",
        cv=TimeSeriesSplit(n_splits=3, gap=HORIZON_DAYS),
    )
    pipeline.fit(train_frame[FEATURE_COLS], train_y)
    test_probability = pipeline.predict_proba(test_frame[FEATURE_COLS])[:, 1]
    metrics = {
        "test_rows": int(len(test_frame)),
        "test_positive_rate": float(test_y.mean()),
        "brier_score": float(brier_score_loss(test_y, test_probability)),
        "roc_auc": (
            float(roc_auc_score(test_y, test_probability))
            if test_y.nunique() == 2 else None
        ),
        "test_start": test_frame["date"].min().date().isoformat(),
        "test_end": test_frame["date"].max().date().isoformat(),
    }

    artifact = {
        "model_version": "pontianak-logistic-v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pipeline": pipeline,
        "feature_cols": FEATURE_COLS,
        "horizon_days": HORIZON_DAYS,
        "target_station": "Pontianak - Sungai Kapuas",
        "flood_threshold_m3s": p90,
        "awas_threshold_m3s": p95,
        "selected_threshold": P_STAR,
        "selected_calibration": "sigmoid",
        "training_rows": int(len(train_frame)),
        "training_start": train_frame["date"].min().date().isoformat(),
        "training_end": train_frame["date"].max().date().isoformat(),
        "test_metrics": metrics,
        "target_definition": "GloFAS discharge reaches training P90 on any of t+1..t+3",
    }
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with MODEL_PATH.open("wb") as model_file:
        pickle.dump(artifact, model_file)
    (MODEL_PATH.with_suffix(".json")).write_text(
        json.dumps({key: value for key, value in artifact.items() if key != "pipeline"},
                   indent=2),
        encoding="utf-8",
    )
    return artifact


if __name__ == "__main__":
    load_dotenv()
    trained = train()
    print(json.dumps({
        "model_path": str(MODEL_PATH),
        "model_version": trained["model_version"],
        "training_rows": trained["training_rows"],
        "test_metrics": trained["test_metrics"],
    }, indent=2))
