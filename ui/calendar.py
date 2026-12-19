"""Keyless upcoming US earnings release calendar; no paid inference."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Lock
from zoneinfo import ZoneInfo
import time
import requests

SOURCE = 'https://www.nasdaq.com/market-activity/earnings'
API = 'https://api.nasdaq.com/api/calendar/earnings'
CACHE = {}
LOCK = Lock()
TTL = 1800
HEADERS = {'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json', 'Referer': SOURCE}


def cap(value):
    try:
        return float(str(value).replace('$', '').replace(',', ''))
    except (ValueError, TypeError):
        return 0


def get_day(day):
    with LOCK:
        cached = CACHE.get(day)
    if cached and time.time() - cached[0] < TTL:
        return cached[1], False, None
    try:
        response = requests.get(API, params={'date': day}, headers=HEADERS, timeout=5)
        response.raise_for_status()
        body = response.json()
        data = body.get('data')
        if not isinstance(data, dict) or 'rows' not in data:
            raise ValueError('Calendar unavailable')
        raw = data['rows']
        if raw is None:
            raw = []
        if not isinstance(raw, list):
            raise ValueError('Unexpected calendar format')
        rows = []
        for row in raw:
            symbol = str(row.get('symbol') or '').strip()
            if not symbol:
                continue
            timing = str(row.get('time') or '').lower()
            label = {'time-pre-market': 'Before market opens', 'time-after-hours': 'After market closes', 'time-during-market': 'During market hours', 'pre-market': 'Before market opens', 'after-hours': 'After market closes'}.get(timing, 'Time not announced')
            rows.append({'ticker': symbol, 'name': str(row.get('name') or symbol), 'date': day, 'timing': label, 'market_cap': cap(row.get('marketCap'))})
        rows.sort(key=lambda x: -x['market_cap'])
        with LOCK:
            CACHE[day] = (time.time(), rows)
            for key in list(CACHE):
                if key < datetime.now(ZoneInfo('America/New_York')).date().isoformat():
                    CACHE.pop(key, None)
        return rows, False, None
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        if cached:
            return cached[1], True, None
        return [], False, day


def upcoming():
    today = datetime.now(ZoneInfo('America/New_York')).date()
    # The next two calendar weeks; exclude today because today's releases may be over.
    dates = [(today + timedelta(days=i)).isoformat() for i in range(1, 15) if (today + timedelta(days=i)).weekday() < 5]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(get_day, dates))
    return {'events': [row for rows, _, _ in results for row in rows],
            'missing_dates': [error for _, _, error in results if error],
            'stale': any(stale for _, stale, _ in results),
            'start': (today + timedelta(days=1)).isoformat(), 'end': (today + timedelta(days=14)).isoformat(),
            'source': SOURCE, 'timezone': 'ET'}
