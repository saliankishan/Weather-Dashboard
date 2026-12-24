import unittest
from unittest.mock import Mock, patch

import requests

import app as weather_app


class WeatherFetchTests(unittest.TestCase):
    def setUp(self):
        weather_app._CACHE.clear()
        self.api_key = patch.object(weather_app, "API_KEY", "test-key")
        self.api_key.start()
        self.addCleanup(self.api_key.stop)

    def tearDown(self):
        weather_app._CACHE.clear()

    def response(self, payload, status=200):
        result = Mock()
        result.status_code = status
        result.json.return_value = payload
        return result

    @patch.object(weather_app, "API_KEY", None)
    def test_missing_api_key_returns_clear_service_error(self):
        with self.assertRaises(weather_app.WeatherError) as caught:
            weather_app._get("weather", q="London")

        self.assertEqual(caught.exception.status, 503)
        self.assertIn("not configured", caught.exception.message)

    @patch("app.requests.get", side_effect=requests.Timeout)
    def test_timeout_returns_gateway_timeout(self, mock_get):
        with self.assertRaises(weather_app.WeatherError) as caught:
            weather_app._get("weather", q="London")

        self.assertEqual(caught.exception.status, 504)
        mock_get.assert_called_once()

    @patch("app.requests.get", side_effect=requests.ConnectionError)
    def test_connection_error_returns_service_unavailable(self, mock_get):
        with self.assertRaises(weather_app.WeatherError) as caught:
            weather_app._get("weather", q="London")

        self.assertEqual(caught.exception.status, 503)

    @patch("app.requests.get")
    def test_non_json_response_returns_bad_gateway(self, mock_get):
        response = Mock(status_code=200)
        response.json.side_effect = ValueError("not JSON")
        mock_get.return_value = response

        with self.assertRaises(weather_app.WeatherError) as caught:
            weather_app._get("weather", q="London")

        self.assertEqual(caught.exception.status, 502)

    @patch("app.requests.get")
    def test_non_object_json_response_returns_bad_gateway(self, mock_get):
        mock_get.return_value = self.response(["unexpected"], status=200)

        with self.assertRaises(weather_app.WeatherError) as caught:
            weather_app._get("weather", q="London")

        self.assertEqual(caught.exception.status, 502)

    @patch("app.requests.get")
    def test_provider_404_is_preserved(self, mock_get):
        mock_get.return_value = self.response(
            {"cod": "404", "message": "city not found"}, status=404
        )

        with self.assertRaises(weather_app.WeatherError) as caught:
            weather_app._get("weather", q="NoSuchCity")

        self.assertEqual(caught.exception.status, 404)

    @patch("app.requests.get")
    def test_provider_429_is_preserved(self, mock_get):
        mock_get.return_value = self.response(
            {"cod": "429", "message": "rate limit"}, status=429
        )

        with self.assertRaises(weather_app.WeatherError) as caught:
            weather_app._get("weather", q="London")

        self.assertEqual(caught.exception.status, 429)

    @patch("app.requests.get")
    def test_successful_response_is_cached(self, mock_get):
        payload = {"cod": "200", "name": "London"}
        mock_get.return_value = self.response(payload)

        first = weather_app._get("weather", q="London")
        second = weather_app._get("weather", q="London")

        self.assertEqual(first, payload)
        self.assertIs(second, first)
        mock_get.assert_called_once()

    @patch("app.requests.get")
    def test_http_server_error_returns_service_unavailable(self, mock_get):
        mock_get.return_value = self.response(
            {"message": "upstream error"}, status=500
        )

        with self.assertRaises(weather_app.WeatherError) as caught:
            weather_app._get("weather", q="London")

        self.assertEqual(caught.exception.status, 503)


class WeatherRouteTests(unittest.TestCase):
    def test_weather_api_requires_city_parameter(self):
        client = weather_app.app.test_client()

        response = client.get("/api/weather")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json(), {"error": "Missing ?city="})


if __name__ == "__main__":
    unittest.main()
