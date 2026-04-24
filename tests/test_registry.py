"""Tests for scrapers/registry.py — pattern matching + filter wrapper."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from unittest.mock import MagicMock

from scrapers.registry import (
    get_scraper, detect_site, SCRAPERS, SUPPORTED_SITES, _FilterableScraper,
)
from scrapers.amazon_jobs import AmazonJobsScraper
from scrapers.apple_jobs  import AppleJobsScraper
from scrapers.greenhouse  import GreenhouseScraper
from scrapers.wttj        import WTTJScraper


class TestGetScraper:
    def test_amazon(self):
        sc = get_scraper("https://www.amazon.jobs/de/search")
        assert isinstance(sc._inner, AmazonJobsScraper)

    def test_apple(self):
        sc = get_scraper("https://jobs.apple.com/en-us/search")
        assert isinstance(sc._inner, AppleJobsScraper)

    def test_wttj(self):
        sc = get_scraper("https://www.welcometothejungle.com/companies/x/jobs")
        assert isinstance(sc._inner, WTTJScraper)

    def test_otta(self):
        sc = get_scraper("https://otta.com/jobs/x")
        assert isinstance(sc._inner, WTTJScraper)

    def test_greenhouse_eu(self):
        sc = get_scraper("https://job-boards.eu.greenhouse.io/moia")
        assert isinstance(sc._inner, GreenhouseScraper)

    def test_greenhouse_classic(self):
        sc = get_scraper("https://boards.greenhouse.io/airbnb")
        assert isinstance(sc._inner, GreenhouseScraper)

    def test_greenhouse_unified(self):
        sc = get_scraper("https://job-boards.greenhouse.io/stripe/jobs/123")
        assert isinstance(sc._inner, GreenhouseScraper)

    def test_greenhouse_legacy_subdomain(self):
        sc = get_scraper("https://acme.greenhouse.io/jobs/123")
        assert isinstance(sc._inner, GreenhouseScraper)

    def test_unknown_returns_none(self):
        assert get_scraper("https://unknown.example.com/jobs") is None
        assert get_scraper("") is None
        assert get_scraper(None) is None

    def test_hh_ru_no_longer_supported(self):
        # We dropped hh.ru — confirm the registry returns None.
        assert get_scraper("https://hh.ru/vacancies/qa-engineer") is None


class TestDetectSite:
    def test_known(self):
        assert detect_site("https://amazon.jobs/de/x")["icon"] == "amazon"
        assert detect_site("https://jobs.apple.com/x")["icon"] == "apple"
        assert detect_site("https://welcometothejungle.com/x")["icon"] == "wttj"
        assert detect_site("https://job-boards.eu.greenhouse.io/x")["icon"] == "greenhouse"

    def test_unknown(self):
        assert detect_site("https://example.com") is None
        assert detect_site(None) is None


class TestFilterableScraper:
    def test_native_support_forwards_kwarg(self):
        # GreenhouseScraper accepts location_filter natively
        gh = GreenhouseScraper()
        wrapped = _FilterableScraper(gh)
        assert wrapped._native_filter is True

    def test_inner_without_native_support_uses_post_filter(self):
        # WTTJ doesn't accept location_filter natively (yet)
        wrapped = _FilterableScraper(WTTJScraper())
        assert wrapped._native_filter is False

    def test_post_filter_applies(self):
        # Set up a fake scraper that returns 2 jobs in different countries
        fake = MagicMock()
        fake.fetch_jobs = lambda url: [
            {"title": "DE", "location": "Berlin, Germany"},
            {"title": "FR", "location": "Paris, France"},
        ]
        wrapped = _FilterableScraper(fake)
        out = wrapped.fetch_jobs("http://x", location_filter=["Germany"])
        assert len(out) == 1 and out[0]["title"] == "DE"

    def test_no_filter_passes_through(self):
        fake = MagicMock()
        fake.fetch_jobs = lambda url: [{"title": "A"}, {"title": "B"}]
        wrapped = _FilterableScraper(fake)
        out = wrapped.fetch_jobs("http://x")
        assert len(out) == 2


class TestSupportedSitesCatalogue:
    def test_has_greenhouse(self):
        assert any(s["icon"] == "greenhouse" for s in SUPPORTED_SITES)

    def test_no_hh_ru(self):
        # We dropped hh.ru from the public catalogue.
        for s in SUPPORTED_SITES:
            assert "hh.ru" not in s["pattern"]
            assert "hh" not in s["icon"]
