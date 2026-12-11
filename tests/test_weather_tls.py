import unittest
from unittest.mock import MagicMock, patch

from core import weather_met


class WeatherTlsTests(unittest.TestCase):
    def test_weather_fetch_uses_shared_verified_ca_context(self):
        context = object()
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {"Content-Type": "application/json"}
        response.read.return_value = b"{}"

        with patch("core.tls.context", return_value=context):
            with patch("urllib.request.urlopen", return_value=response) as urlopen:
                result = weather_met._weather_fetch("https://weather.example/data", {})

        self.assertIs(urlopen.call_args.kwargs["context"], context)
        self.assertEqual(result, (200, {"content-type": "application/json"}, b"{}"))


if __name__ == "__main__":
    unittest.main()
