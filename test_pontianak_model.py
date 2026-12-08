import unittest

import pandas as pd

from pontianak_model import HORIZON_DAYS, build_feature_frame, classify_tier


class TestPontianakFeatures(unittest.TestCase):
    def setUp(self):
        self.daily = pd.DataFrame({
            "date": pd.date_range("2025-01-01", periods=20, freq="D"),
            "river_discharge_m3s": [float(value) for value in range(100, 120)],
            "rainfall_mm": [float(value % 5) for value in range(20)],
        })

    def test_target_uses_only_next_three_discharge_values(self):
        frame = build_feature_frame(self.daily)
        target = f"future_max_{HORIZON_DAYS}d"

        self.assertEqual(frame.loc[10, target], 113.0)
        self.assertTrue(frame[target].tail(HORIZON_DAYS).isna().all())

    def test_future_changes_do_not_change_past_features(self):
        before = build_feature_frame(self.daily)
        changed = self.daily.copy()
        changed.loc[11:, "river_discharge_m3s"] = 9999.0
        after = build_feature_frame(changed)

        pd.testing.assert_frame_equal(
            before.loc[:10, ["q_lag_0", "q_roll_mean_7", "rain_roll_14"]],
            after.loc[:10, ["q_lag_0", "q_roll_mean_7", "rain_roll_14"]],
        )

    def test_missing_dates_do_not_shorten_the_forecast_horizon(self):
        incomplete = self.daily.drop(index=11).reset_index(drop=True)
        frame = build_feature_frame(incomplete)

        self.assertEqual(len(frame), len(self.daily))
        self.assertTrue(pd.isna(frame.loc[10, f"future_max_{HORIZON_DAYS}d"]))


class TestPontianakAlertTier(unittest.TestCase):
    def test_alert_tiers(self):
        self.assertEqual(classify_tier(0.05, 100.0, 120.0, 130.0, False), "NORMAL")
        self.assertEqual(classify_tier(0.2, 100.0, 120.0, 90.0, False), "WASPADA")
        self.assertEqual(classify_tier(0.2, 100.0, 120.0, 110.0, False), "SIAGA")
        self.assertEqual(classify_tier(0.2, 100.0, 120.0, 130.0, False), "AWAS")

    def test_critical_trend_can_trigger_siaga(self):
        self.assertEqual(classify_tier(0.2, 100.0, 120.0, 90.0, True), "SIAGA")


if __name__ == "__main__":
    unittest.main()
