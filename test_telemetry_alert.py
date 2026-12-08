import unittest
from datetime import datetime, timezone

from run_pipeline import build_alarm_result


class TestTelemetryAlarmStatus(unittest.TestCase):
    def setUp(self):
        self.row = {
            "id": 12,
            "water_level_cm": 316.5,
            "battery_pct": 99.5,
            "local_alarm_triggered": True,
            "data_label": "SIMULASI",
            "recorded_at": datetime(2026, 12, 6, tzinfo=timezone.utc),
            "received_at": None,
        }

    def test_alarm_flag_is_reported_directly(self):
        result = build_alarm_result(self.row)

        self.assertEqual(result["status"], "ALARM")
        self.assertTrue(result["local_alarm_triggered"])
        self.assertTrue(result["is_simulated"])
        self.assertIsNone(result["received_at"])

    def test_false_alarm_flag_reports_no_alarm(self):
        self.row["local_alarm_triggered"] = False

        result = build_alarm_result(self.row)

        self.assertEqual(result["status"], "NO_ALARM")
        self.assertFalse(result["local_alarm_triggered"])

    def test_missing_alarm_flag_is_unknown(self):
        self.row["local_alarm_triggered"] = None

        result = build_alarm_result(self.row)

        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIsNone(result["local_alarm_triggered"])


if __name__ == "__main__":
    unittest.main()
