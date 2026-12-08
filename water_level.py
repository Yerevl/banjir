from __future__ import annotations

from math import isfinite
from typing import Iterable


CalibrationPoint = tuple[float, float]


def normalize_calibration_points(
    points: Iterable[tuple[float, float]],
) -> tuple[CalibrationPoint, ...]:
    normalized = tuple(sorted(
        ((float(discharge), float(level)) for discharge, level in points),
        key=lambda point: point[0],
    ))
    for discharge, level in normalized:
        if not isfinite(discharge) or discharge < 0:
            raise ValueError("Calibration discharge must be finite and non-negative.")
        if not isfinite(level):
            raise ValueError("Calibration water levels must be finite.")

    for previous, current in zip(normalized, normalized[1:]):
        if current[0] == previous[0]:
            raise ValueError("Calibration discharge values must be unique per station.")
        if current[1] < previous[1]:
            raise ValueError(
                "Calibration water level must not decrease as discharge increases."
            )
    return normalized


def estimate_water_level_m(
    discharge_m3s: float | None,
    calibration_points: Iterable[tuple[float, float]],
) -> float | None:
    if discharge_m3s is None:
        return None

    discharge = float(discharge_m3s)
    if not isfinite(discharge) or discharge < 0:
        raise ValueError("Discharge must be finite and non-negative.")

    points = normalize_calibration_points(calibration_points)
    if not points or discharge < points[0][0] or discharge > points[-1][0]:
        return None

    for (lower_q, lower_level), (upper_q, upper_level) in zip(points, points[1:]):
        if discharge == lower_q:
            return lower_level
        if lower_q < discharge <= upper_q:
            fraction = (discharge - lower_q) / (upper_q - lower_q)
            return lower_level + fraction * (upper_level - lower_level)

    return points[-1][1] if discharge == points[-1][0] else None
