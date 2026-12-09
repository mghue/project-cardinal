import json
import subprocess
import unittest
from unittest.mock import patch, Mock
from a3_assistant.public_tools import search, weather


class PublicToolsTests(unittest.TestCase):
    @patch('a3_assistant.public_tools.subprocess.run')
    def test_search_query_is_literal_and_credentials_not_inherited(self, run):
        run.return_value = Mock(returncode=0, stdout=b'[]')
        query = 'literal $(touch /tmp/should-not-exist)'
        self.assertEqual(search(query)['results'], [])
        args, kwargs = run.call_args
        self.assertIn(query, args[0])
        self.assertFalse(kwargs.get('shell', False))
        self.assertEqual(set(kwargs['env']), {'PATH', 'HOME'})
        self.assertEqual(kwargs['timeout'], 35)

    @patch('a3_assistant.public_tools.subprocess.run', side_effect=subprocess.TimeoutExpired('search', 35))
    def test_search_timeout_propagates_as_failure(self, run):
        with self.assertRaises(subprocess.TimeoutExpired):
            search('public test')

    @patch('a3_assistant.public_tools.fetch_json')
    def test_weather_preserves_returned_location_units_and_timezone(self, fetch):
        fetch.side_effect = [{'results': [{'name': 'Example', 'country': 'Exampleland',
                               'latitude': 1, 'longitude': 2}]},
                             {'timezone': 'Etc/UTC', 'current': {'temperature_2m': 20},
                              'current_units': {'temperature_2m': 'Celsius'}}]
        result = weather('Example')
        self.assertEqual(result['location']['country'], 'Exampleland')
        self.assertEqual(result['timezone'], 'Etc/UTC')
        self.assertEqual(result['current_units']['temperature_2m'], 'Celsius')

    @patch('a3_assistant.public_tools.fetch_json', return_value={'results': []})
    def test_missing_city_is_an_error(self, fetch):
        with self.assertRaises(ValueError):
            weather('nonexistent')


class WeatherFallbackTests(unittest.TestCase):
    @patch('a3_assistant.public_tools.fetch_json')
    def test_us_failure_uses_forecast_without_fabricating_current_weather(self, fetch):
        from urllib.error import URLError
        fetch.side_effect = [
            {'results':[{'name':'Los Angeles','country_code':'US','latitude':34.05,'longitude':-118.24}]},
            URLError('temporary outage'),
            {'properties':{'timeZone':'America/Los_Angeles','forecast':'https://api.weather.gov/gridpoints/LOX/155,45/forecast'}},
            {'properties':{'periods':[{'name':'Tonight','temperature':55,'temperatureUnit':'F'}]}}]
        result=weather('Los Angeles','US')
        self.assertTrue(result['fallback'])
        self.assertIsNone(result['current'])
        self.assertEqual(result['forecast_periods'][0]['temperatureUnit'],'F')

    @patch('a3_assistant.public_tools.fetch_json')
    def test_untrusted_discovery_cannot_send_forecast_request_elsewhere(self, fetch):
        from urllib.error import URLError
        fetch.side_effect = [
            {'results':[{'name':'Example','country_code':'US','latitude':1,'longitude':2}]},
            URLError('outage'),
            {'properties':{'forecast':'https://unrelated.invalid/collect'}}]
        with self.assertRaises(ValueError):weather('Example','US')
        self.assertEqual(fetch.call_count,3)

    @patch('a3_assistant.public_tools.fetch_json')
    def test_non_us_failure_does_not_invent_nws_coverage(self, fetch):
        from urllib.error import URLError
        fetch.side_effect = [{'results':[{'name':'Paris','country_code':'FR','latitude':1,'longitude':2}]},URLError('outage')]
        with self.assertRaises(URLError):weather('Paris','FR')
        self.assertEqual(fetch.call_count,2)


class SearchRecoveryTests(unittest.TestCase):
    @patch('a3_assistant.public_tools.subprocess.run')
    def test_one_retry_is_bounded_and_retains_minimal_environment(self, run):
        run.side_effect = [Mock(returncode=1,stdout=b''),Mock(returncode=0,stdout=b'[]')]
        result=search('public synthetic query')
        self.assertEqual(result['attempts'],2)
        self.assertEqual(run.call_count,2)
        self.assertLessEqual(run.call_args.kwargs['timeout'],35)
        self.assertEqual(set(run.call_args.kwargs['env']),{'PATH','HOME'})
