import unittest

from fetch_data import fetch_historical_data


class TestHistoricalFetchRange(unittest.TestCase):
    def test_rejects_dates_before_glofas_history(self):
        with self.assertRaisesRegex(ValueError, "starts on 1984-01-01"):
            fetch_historical_data("1983-12-31")


if __name__ == "__main__":
    unittest.main()
