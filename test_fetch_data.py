import unittest
from datetime import date

from fetch_data import LOCATIONS, _records_from_locations, fetch_historical_data


class TestHistoricalFetchRange(unittest.TestCase):
    def test_rejects_dates_before_glofas_history(self):
        with self.assertRaisesRegex(ValueError, "starts on 1984-01-01"):
            fetch_historical_data("1983-12-31")


class TestMultiLocationRecords(unittest.TestCase):
    def test_records_keep_location_names_and_coordinates(self):
        responses = [
            {
                "daily": {
                    "time": ["2026-01-01"],
                    "river_discharge": [index + 1],
                }
            }
            for index in range(len(LOCATIONS))
        ]

        records = _records_from_locations(
            responses, "Open-Meteo Flood (GloFAS)", "river_discharge",
            "river_discharge_m3s", date(2026, 1, 1)
        )

        self.assertEqual(
            [(record["location_name"], record["latitude"], record["longitude"])
             for record in records],
            list(LOCATIONS),
        )


if __name__ == "__main__":
    unittest.main()
