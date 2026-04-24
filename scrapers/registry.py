"""
scrapers/registry.py
══════════════════════════════════════════════════════════════════
Single source of truth for "which scraper handles which URL pattern".

Patterns are matched by simple substring on the lowercase URL — order
matters: more specific patterns should appear before more generic
ones.

Location filtering
------------------
Every scraper accessed via `get_scraper()` is automatically wrapped so
that `fetch_jobs(url, location_filter=[...])` works regardless of
whether the underlying scraper supports the kwarg natively. Scrapers
that DO accept it natively (e.g. GreenhouseScraper) get the value
forwarded; the others have the filter applied post-fetch.
"""

from __future__ import annotations
import inspect
import logging

from scrapers.amazon_jobs import AmazonJobsScraper
from scrapers.apple_jobs  import AppleJobsScraper
from scrapers.greenhouse  import GreenhouseScraper
from scrapers.wttj        import WTTJScraper
from scrapers._filter     import filter_jobs

log = logging.getLogger(__name__)

# (pattern, cls, name, icon)  — most specific patterns first.
SCRAPERS: list[tuple] = [
    ("amazon.jobs",                 AmazonJobsScraper, "Amazon Jobs",          "amazon"),
    ("jobs.apple.com",              AppleJobsScraper,  "Apple Jobs",           "apple"),
    ("welcometothejungle.com",      WTTJScraper,       "Welcome to the Jungle","wttj"),
    ("otta.com",                    WTTJScraper,       "Otta (WTTJ)",          "wttj"),

    # Greenhouse — most specific first, then catch-all
    ("job-boards.eu.greenhouse.io", GreenhouseScraper, "Greenhouse (EU)",      "greenhouse"),
    ("job-boards.greenhouse.io",    GreenhouseScraper, "Greenhouse",           "greenhouse"),
    ("boards.greenhouse.io",        GreenhouseScraper, "Greenhouse (legacy)",  "greenhouse"),
    ("greenhouse.io",               GreenhouseScraper, "Greenhouse (custom)",  "greenhouse"),
]

SUPPORTED_SITES: list[dict] = [
    {"pattern": "amazon.jobs",            "name": "Amazon Jobs",
     "icon": "amazon",
     "example_url": "https://www.amazon.jobs/de/search?base_query=SDET"},
    {"pattern": "jobs.apple.com",         "name": "Apple Jobs",
     "icon": "apple",
     "example_url": "https://jobs.apple.com/en-us/search?location=germany-DEU"},
    {"pattern": "welcometothejungle.com", "name": "Welcome to the Jungle",
     "icon": "wttj",
     "example_url": "https://app.welcometothejungle.com/jobs/search?query=SDET+Berlin"},
    {"pattern": "greenhouse.io",          "name": "Greenhouse (any company)",
     "icon": "greenhouse",
     "example_url": "https://job-boards.eu.greenhouse.io/moia"},
]


class _FilterableScraper:
    """
    Thin proxy that forwards `fetch_jobs(...)` to the inner scraper but
    guarantees the `location_filter` kwarg is honoured.
    """
    def __init__(self, inner):
        self._inner = inner
        try:
            sig = inspect.signature(inner.fetch_jobs)
            self._native_filter = "location_filter" in sig.parameters
        except (TypeError, ValueError):
            self._native_filter = False

    def fetch_jobs(self, url: str, *, location_filter=None, **kwargs):
        if self._native_filter:
            return self._inner.fetch_jobs(
                url, location_filter=location_filter, **kwargs,
            )
        jobs = self._inner.fetch_jobs(url, **kwargs)
        return filter_jobs(jobs, location_filter)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def get_scraper(url: str):
    """Return a wrapped scraper instance that handles `url`, or None."""
    if not url:
        return None
    url_lower = url.lower()
    for pattern, cls, *_ in SCRAPERS:
        if pattern in url_lower:
            return _FilterableScraper(cls())
    return None


def detect_site(url: str) -> dict | None:
    """Resolve a URL to a SUPPORTED_SITES descriptor."""
    if not url:
        return None
    url_lower = url.lower()
    for site in SUPPORTED_SITES:
        if site["pattern"] in url_lower:
            return site
    return None
