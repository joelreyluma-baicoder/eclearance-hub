"""R6: clearance deadline that skips weekends and Philippine public holidays (Nager.Date)."""
import logging
import re
import time
from datetime import date, timedelta

import requests

log = logging.getLogger("deadline")

NAGER_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/PH"
TIMEOUT = 5
CACHE_SECONDS = 24 * 3600
_cache = {}  # year -> (fetched_at, set of date objects)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def get_holidays(year):
    """Return a set of holiday dates for the year. If the service is down, return
    an empty set and log a warning, so the deadline still works (weekends only)."""
    cached = _cache.get(year)
    if cached and time.time() - cached[0] < CACHE_SECONDS:
        return cached[1]
    try:
        resp = requests.get(NAGER_URL.format(year=year), timeout=TIMEOUT)
        resp.raise_for_status()
        holidays = {date.fromisoformat(h["date"]) for h in resp.json()}
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        log.warning("Holiday lookup failed for %s (%s); using weekends only",
                    year, exc.__class__.__name__)
        return cached[1] if cached else set()
    _cache[year] = (time.time(), holidays)
    return holidays


def is_working_day(d):
    return d.weekday() < 5 and d not in get_holidays(d.year)


def add_working_days(start, days):
    """Return the date that is `days` working days after `start`."""
    if not 1 <= days <= 60:
        raise ValueError("days must be between 1 and 60")
    d = start
    while days > 0:
        d += timedelta(days=1)
        if is_working_day(d):
            days -= 1
    return d


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    print("PH holidays 2026:", len(get_holidays(2026)))
    print("5 working days after 2026-12-23 ->", add_working_days(date(2026, 12, 23), 5))