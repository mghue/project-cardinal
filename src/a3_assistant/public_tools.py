"""Keyless search and city weather helpers. AI attribution: Codex, Nov 6 2026.

References: https://github.com/deedy5/ddgs and https://open-meteo.com/en/docs
Search runs in an expendable process to enforce an overall time limit.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from urllib.error import URLError


def fetch_json(url, params):
    target = url + ('?' + urlencode(params) if params else '')
    request = Request(target, headers={'User-Agent': 'Cardinal-A3 (https://github.com/mghue/cardinal-skills)'})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def nws_forecast(location, primary_error):
    """US forecast fallback, not a substitute current observation.

    Adapted from https://www.weather.gov/documentation/services-web-api -- use
    the points discovery endpoint, required User-Agent and returned forecast URL.
    """
    point = fetch_json('https://api.weather.gov/points/' +
                       str(location['latitude']) + ',' + str(location['longitude']), {})
    properties = point['properties']
    url = properties['forecast']
    parts = urlsplit(url)
    if (parts.scheme != 'https' or parts.netloc != 'api.weather.gov'
            or not parts.path.startswith('/gridpoints/') or parts.query or parts.fragment):
        raise ValueError('Unexpected NWS forecast URL')
    periods = fetch_json(url, {}).get('properties', {}).get('periods', [])
    if not periods:
        raise ValueError('NWS returned no forecast periods')
    return {'source': 'NOAA National Weather Service', 'source_url': url,
            'retrieved_utc': datetime.now(timezone.utc).isoformat(),
            'location': {key: location.get(key) for key in ('name','admin1','country','latitude','longitude')},
            'geocoding_source': 'Open-Meteo', 'timezone': properties.get('timeZone'),
            'current': None, 'current_units': None,
            'forecast_periods': [{k: row.get(k) for k in
                ('name','startTime','endTime','temperature','temperatureUnit','windSpeed','shortForecast')}
                for row in periods[:6]],
            'fallback': True, 'primary_error_type': type(primary_error).__name__,
            'note': 'Open-Meteo forecast unavailable; NWS forecast periods are not current observations.'}


def weather(city, country=None):
    if not 2 <= len(city) <= 120 or (country and (len(country) != 2 or not country.isalpha())):
        raise ValueError('Provide a city and optional two-letter country code')
    params = {'name': city, 'count': 5, 'language': 'en', 'format': 'json'}
    if country:
        params['countryCode'] = country.upper()
    choices = fetch_json('https://geocoding-api.open-meteo.com/v1/search', params).get('results', [])
    if not choices:
        raise ValueError('City not found')
    location = choices[0]
    try:
        forecast = fetch_json('https://api.open-meteo.com/v1/forecast', {
            'latitude': location['latitude'], 'longitude': location['longitude'],
            'current': 'temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m',
            'daily': 'temperature_2m_max,temperature_2m_min,precipitation_probability_max',
            'forecast_days': 3, 'timezone': 'auto', 'temperature_unit': 'celsius', 'wind_speed_unit': 'kmh'})
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        if str(location.get('country_code', '')).upper() != 'US':
            raise
        return nws_forecast(location, error)
    return {'source': 'Open-Meteo', 'source_url': 'https://open-meteo.com/',
            'retrieved_utc': datetime.now(timezone.utc).isoformat(),
            'location': {key: location.get(key) for key in ('name', 'admin1', 'country', 'latitude', 'longitude')},
            'timezone': forecast.get('timezone'), 'current': forecast.get('current'),
            'current_units': forecast.get('current_units'), 'daily': forecast.get('daily'),
            'daily_units': forecast.get('daily_units')}


def search(query, limit=5):
    if not 2 <= len(query) <= 300 or not 1 <= limit <= 5:
        raise ValueError('Query must be 2–300 characters and limit 1–5')
    # No shell interpolation and no credential-bearing environment is passed.
    began = time.monotonic()
    for attempt in range(2):
        remaining = 35 if attempt == 0 else 35 - (time.monotonic() - began)
        if remaining < 1:
            break
        result = subprocess.run(['/app/search-venv/bin/python', str(Path(__file__).resolve()),
                                 '_search', query, '--limit', str(limit)],
                                capture_output=True, timeout=remaining,
                                env={'PATH': '/usr/bin:/bin', 'HOME': '/tmp'})
        if result.returncode == 0:
            hits = json.loads(result.stdout)
            return {'source': 'DDGS metasearch', 'retrieved_utc': datetime.now(timezone.utc).isoformat(),
                    'query': query, 'results': hits, 'attempts': attempt + 1}
    raise RuntimeError('Search provider unavailable or rate-limited after bounded attempts')


def search_worker(query, limit):
    from ddgs import DDGS
    results = []
    with DDGS(timeout=10) as client:
        for hit in client.text(query, max_results=limit, safesearch='moderate'):
            url = str(hit.get('href') or hit.get('url') or '')
            parts = urlsplit(url)
            if parts.scheme not in {'https', 'http'} or not parts.hostname or parts.username or parts.password:
                continue
            results.append({'title': str(hit.get('title', ''))[:300], 'url': url[:2000],
                            'snippet': str(hit.get('body', ''))[:1500]})
            if len(results) >= limit:
                break
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['weather', 'search', '_search'])
    parser.add_argument('query', help='City name for weather, search query otherwise')
    parser.add_argument('--country', help='Two-letter country code for weather')
    parser.add_argument('--limit', type=int, default=5)
    args = parser.parse_args()
    try:
        if args.operation == 'weather':
            result = weather(args.query, args.country)
        elif args.operation == 'search':
            result = search(args.query, args.limit)
        else:
            result = search_worker(args.query, args.limit)
        print(json.dumps(result))
    except Exception as error:
        print(json.dumps({'error': type(error).__name__, 'message': 'Public data request failed; do not invent results.'}))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
