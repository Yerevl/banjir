"""Feature and alert logic for the Pontianak daily high-discharge model."""
from __future__ import annotations

import numpy as np
import pandas as pd

HORIZON_DAYS = 3
P_STAR = 1.0 / 11.0
FEATURE_COLS = [
    "q_lag_0", "q_lag_1", "q_lag_2", "q_lag_3", "q_lag_7",
    "q_roll_mean_3", "q_roll_mean_7", "q_roll_max_7", "q_roll_std_7",
    "q_diff_1", "q_diff_3",
    "rain_roll_3", "rain_roll_7", "rain_roll_14",
    "doy_sin", "doy_cos",
]


def build_feature_frame(daily: pd.DataFrame) -> pd.DataFrame:
    required = {"date", "river_discharge_m3s", "rainfall_mm"}
    missing = required.difference(daily.columns)
    if missing:
        raise ValueError(f"Daily data is missing columns: {', '.join(sorted(missing))}")

    df = daily.copy()
    df["date"] = pd.to_datetime(df["date"], utc=True).dt.tz_localize(None)
    df = df.sort_values("date").drop_duplicates("date", keep="last").set_index("date")
    if df.empty:
        raise ValueError("Daily data is empty.")
    full_dates = pd.date_range(df.index.min(), df.index.max(), freq="D")
    df = df.reindex(full_dates)
    df.index.name = "date"
    df = df.reset_index()
    q = pd.to_numeric(df["river_discharge_m3s"], errors="coerce")
    rain = pd.to_numeric(df["rainfall_mm"], errors="coerce").fillna(0.0)

    df["q_lag_0"] = q
    for lag in (1, 2, 3, 7):
        df[f"q_lag_{lag}"] = q.shift(lag)
    df["q_roll_mean_3"] = q.rolling(3, min_periods=1).mean()
    df["q_roll_mean_7"] = q.rolling(7, min_periods=1).mean()
    df["q_roll_max_7"] = q.rolling(7, min_periods=1).max()
    df["q_roll_std_7"] = q.rolling(7, min_periods=2).std().fillna(0.0)
    df["q_diff_1"] = q - q.shift(1)
    df["q_diff_3"] = q - q.shift(3)

    for window in (3, 7, 14):
        df[f"rain_roll_{window}"] = rain.rolling(window, min_periods=1).sum()

    day_of_year = df["date"].dt.day_of_year
    df["doy_sin"] = np.sin(2.0 * np.pi * day_of_year / 365.25)
    df["doy_cos"] = np.cos(2.0 * np.pi * day_of_year / 365.25)

    future = pd.concat(
        [q.shift(-day) for day in range(1, HORIZON_DAYS + 1)],
        axis=1,
    )
    df[f"future_max_{HORIZON_DAYS}d"] = future.max(axis=1)
    df.loc[future.isna().any(axis=1), f"future_max_{HORIZON_DAYS}d"] = np.nan
    return df


def classify_tier(
    probability: float,
    p90: float,
    p95: float,
    forecast_max_3d_m3s: float,
    critical_trend: bool,
) -> str:
    if probability < P_STAR:
        return "NORMAL"
    if forecast_max_3d_m3s >= p95:
        return "AWAS"
    if forecast_max_3d_m3s >= p90 or critical_trend:
        return "SIAGA"
    return "WASPADA"
