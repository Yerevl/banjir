import unittest

from water_level import estimate_water_level_m, normalize_calibration_points


class TestWaterLevelEstimation(unittest.TestCase):
    def setUp(self):
        self.points = [(100.0, 1.0), (300.0, 2.0), (500.0, 4.0)]

    def test_interpolates_between_calibration_points(self):
        self.assertEqual(estimate_water_level_m(200.0, self.points), 1.5)

    def test_returns_exact_calibration_value(self):
        self.assertEqual(estimate_water_level_m(300.0, self.points), 2.0)

    def test_does_not_extrapolate_outside_calibration_range(self):
        self.assertIsNone(estimate_water_level_m(50.0, self.points))
        self.assertIsNone(estimate_water_level_m(600.0, self.points))

    def test_missing_discharge_or_calibration_has_no_estimate(self):
        self.assertIsNone(estimate_water_level_m(None, self.points))
        self.assertIsNone(estimate_water_level_m(200.0, []))

    def test_rejects_non_monotonic_calibration(self):
        with self.assertRaises(ValueError):
            normalize_calibration_points([(100.0, 2.0), (300.0, 1.0)])


if __name__ == "__main__":
    unittest.main()
