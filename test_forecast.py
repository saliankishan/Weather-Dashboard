import unittest
from datetime import datetime
from unittest.mock import patch

import app as weather_app


class FiveDayForecastTests(unittest.TestCase):
    def setUp(self):
        self.today = datetime.now().strftime("%Y-%m-%d")

    def forecast_item(self, date, time, temp, *, low=None, high=None,
                      condition="clear sky", icon="01d", pop=0.0):
        return {
            "dt_txt": f"{date} {time}",
            "main": {
                "temp": temp,
                "temp_min": low if low is not None else temp - 2,
                "temp_max": high if high is not None else temp + 2,
            },
            "weather": [{"description": condition, "icon": icon}],
            "pop": pop,
        }

    @patch.object(weather_app, "_get")
    def test_groups_readings_by_date_and_chooses_nearest_to_noon(self, mock_get):
        mock_get.return_value = {
            "list": [
                self.forecast_item("2030-04-02", "09:00:00", 21),
                self.forecast_item("2030-04-02", "15:00:00", 25),
                self.forecast_item("2030-04-02", "12:00:00", 23,
                                   low=19, high=27, condition="light rain",
                                   icon="10d", pop=0.456),
            ]
        }

        result = weather_app.forecast_5day("London", "imperial")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["temp"], 23)
        self.assertEqual(result[0]["temp_min"], 19)
        self.assertEqual(result[0]["temp_max"], 27)
        self.assertEqual(result[0]["condition"], "light rain")
        self.assertEqual(result[0]["icon"], "10d")
        self.assertEqual(result[0]["chance"], 46)
        mock_get.assert_called_once_with("forecast", q="London", units="imperial")

    @patch.object(weather_app, "_get")
    def test_returns_dates_in_order_and_limits_result_to_five_days(self, mock_get):
        dates = [
            "2030-04-06", "2030-04-02", "2030-04-08",
            "2030-04-04", "2030-04-03", "2030-04-07",
        ]
        mock_get.return_value = {
            "list": [
                self.forecast_item(date, "12:00:00", index + 20)
                for index, date in enumerate(dates)
            ]
        }

        result = weather_app.forecast_5day("London")

        self.assertEqual(
            [day["date"] for day in result],
            ["2030-04-02", "2030-04-03", "2030-04-04",
             "2030-04-06", "2030-04-07"],
        )
        self.assertEqual(len(result), 5)

    @patch.object(weather_app, "_get")
    def test_empty_forecast_returns_empty_list(self, mock_get):
        mock_get.return_value = {"list": []}

        self.assertEqual(weather_app.forecast_5day("London"), [])

    @patch.object(weather_app, "_get")
    def test_missing_list_returns_empty_list(self, mock_get):
        mock_get.return_value = {}

        self.assertEqual(weather_app.forecast_5day("London"), [])

    @patch.object(weather_app, "_get")
    def test_marks_today_and_formats_date_labels(self, mock_get):
        mock_get.return_value = {
            "list": [self.forecast_item(self.today, "12:00:00", 28)]
        }

        result = weather_app.forecast_5day("Manipal")

        self.assertTrue(result[0]["is_today"])
        expected_date = datetime.strptime(self.today, "%Y-%m-%d")
        self.assertEqual(result[0]["weekday"], expected_date.strftime("%a"))
        self.assertEqual(result[0]["pretty"], expected_date.strftime("%d %b"))

    @patch.object(weather_app, "_get")
    def test_non_today_forecast_day_is_not_marked_today(self, mock_get):
        mock_get.return_value = {
            "list": [self.forecast_item("2030-01-02", "12:00:00", 28)]
        }

        result = weather_app.forecast_5day("Manipal")

        self.assertFalse(result[0]["is_today"])


if __name__ == "__main__":
    unittest.main()
