"""Tests for scrapers/greenhouse.py — uses a mocked requests.Session."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from unittest.mock import MagicMock

from scrapers.greenhouse import (
    GreenhouseScraper, _extract_board_slug, _normalise_job, _strip_html,
)


# ─── URL parsing ───────────────────────────────────────────────────────────
class TestExtractBoardSlug:
    def test_classic_board(self):
        slug, jid = _extract_board_slug("https://boards.greenhouse.io/airbnb")
        assert slug == "airbnb" and jid is None

    def test_classic_job(self):
        slug, jid = _extract_board_slug(
            "https://boards.greenhouse.io/airbnb/jobs/1234567"
        )
        assert slug == "airbnb" and jid == "1234567"

    def test_new_unified(self):
        slug, jid = _extract_board_slug(
            "https://job-boards.greenhouse.io/stripe/jobs/9876"
        )
        assert slug == "stripe" and jid == "9876"

    def test_eu(self):
        slug, jid = _extract_board_slug(
            "https://job-boards.eu.greenhouse.io/moia"
        )
        assert slug == "moia" and jid is None

    def test_eu_with_job(self):
        slug, jid = _extract_board_slug(
            "https://job-boards.eu.greenhouse.io/moia/jobs/4833653101"
        )
        assert slug == "moia" and jid == "4833653101"

    def test_query_string_in_job_id(self):
        slug, jid = _extract_board_slug(
            "https://job-boards.eu.greenhouse.io/moia/jobs/4833653101?source=foo"
        )
        assert slug == "moia" and jid == "4833653101"

    def test_legacy_subdomain(self):
        slug, jid = _extract_board_slug("https://acme.greenhouse.io/")
        assert slug == "acme" and jid is None

    def test_legacy_subdomain_job(self):
        slug, jid = _extract_board_slug("https://acme.greenhouse.io/jobs/4242")
        assert slug == "acme" and jid == "4242"

    def test_reserved_subdomain_rejected(self):
        slug, _ = _extract_board_slug("https://api.greenhouse.io/")
        assert slug is None

    def test_non_greenhouse(self):
        assert _extract_board_slug("https://example.com/jobs") == (None, None)
        assert _extract_board_slug("") == (None, None)


# ─── HTML stripping ────────────────────────────────────────────────────────
class TestStripHtml:
    def test_basic(self):
        assert _strip_html("<p>Hello <b>world</b></p>") == "Hello world"

    def test_empty(self):
        assert _strip_html("") == ""
        assert _strip_html(None) == ""

    def test_collapses_whitespace(self):
        assert _strip_html("<div>a\n\n  b</div>") == "a b"


# ─── Job normalisation ─────────────────────────────────────────────────────
class TestNormaliseJob:
    def test_full_job(self):
        raw = {
            "id": 123, "title": "  SDET  ",
            "location": {"name": "Berlin, Germany"},
            "content": "<p>We need <b>Python</b></p>",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/123",
            "departments": [{"name": "Engineering"}],
        }
        out = _normalise_job(raw, "acme")
        assert out["title"] == "SDET"
        assert out["url"] == "https://boards.greenhouse.io/acme/jobs/123"
        assert out["company"] == "Acme"
        assert out["location"] == "Berlin, Germany"
        assert "Python" in out["description"]

    def test_falls_back_to_offices(self):
        raw = {
            "title": "DevOps", "location": {},
            "offices": [{"name": "Berlin"}, {"name": "Vienna"}],
            "absolute_url": "x",
        }
        out = _normalise_job(raw, "acme")
        assert "Berlin" in out["location"] and "Vienna" in out["location"]

    def test_company_pretty_name(self):
        out = _normalise_job({"title": "X", "absolute_url": "x"}, "some-company")
        assert out["company"] == "Some Company"

    def test_empty_location_ok(self):
        out = _normalise_job({"title": "X"}, "acme")
        assert out["location"] == ""

    def test_long_description_truncated(self):
        raw = {"title": "X", "content": "<p>" + "x" * 10000 + "</p>"}
        out = _normalise_job(raw, "acme")
        assert len(out["description"]) <= 5000


# ─── Scraper integration ───────────────────────────────────────────────────
def _mock_session(json_payload, status=200):
    sess = MagicMock()
    resp = MagicMock()
    resp.status_code = status
    resp.url         = "https://boards-api.greenhouse.io/v1/boards/x/jobs"
    resp.json.return_value = json_payload
    resp.raise_for_status = MagicMock()
    sess.get.return_value = resp
    sess.headers = {}
    return sess


class TestGreenhouseScraper:
    def test_invalid_url_returns_empty(self):
        sc = GreenhouseScraper(session=_mock_session({}))
        assert sc.fetch_jobs("https://example.com/foo") == []

    def test_board_listing(self):
        payload = {
            "jobs": [
                {"id": 1, "title": "A",
                 "location": {"name": "Berlin, Germany"},
                 "content": "x",
                 "absolute_url": "https://x/1"},
                {"id": 2, "title": "B",
                 "location": {"name": "Paris, France"},
                 "content": "y",
                 "absolute_url": "https://x/2"},
            ]
        }
        sc = GreenhouseScraper(session=_mock_session(payload))
        jobs = sc.fetch_jobs("https://job-boards.eu.greenhouse.io/moia")
        assert len(jobs) == 2
        assert {j["title"] for j in jobs} == {"A", "B"}

    def test_skips_jobs_without_title(self):
        payload = {"jobs": [
            {"id": 1, "title": "Real", "absolute_url": "https://x/1"},
            {"id": 2, "title": "",     "absolute_url": "https://x/2"},
        ]}
        sc = GreenhouseScraper(session=_mock_session(payload))
        jobs = sc.fetch_jobs("https://job-boards.greenhouse.io/x")
        assert len(jobs) == 1 and jobs[0]["title"] == "Real"

    def test_single_job_url_uses_detail_endpoint(self):
        payload = {
            "id": 42, "title": "Detail",
            "location": {"name": "Berlin, Germany"},
            "content": "<p>desc</p>",
            "absolute_url": "https://x/42",
        }
        sess = _mock_session(payload)
        sc = GreenhouseScraper(session=sess)
        jobs = sc.fetch_jobs(
            "https://job-boards.eu.greenhouse.io/moia/jobs/42"
        )
        assert len(jobs) == 1
        # Must have called the detail endpoint, not the listing one
        called_url = sess.get.call_args[0][0]
        assert called_url.endswith("/v1/boards/moia/jobs/42")

    def test_location_filter_native(self):
        payload = {"jobs": [
            {"id": 1, "title": "DE",
             "location": {"name": "Berlin, Germany"},
             "absolute_url": "https://x/1"},
            {"id": 2, "title": "FR",
             "location": {"name": "Paris, France"},
             "absolute_url": "https://x/2"},
        ]}
        sc = GreenhouseScraper(session=_mock_session(payload))
        jobs = sc.fetch_jobs(
            "https://job-boards.eu.greenhouse.io/x",
            location_filter=["Germany"],
        )
        assert len(jobs) == 1 and jobs[0]["title"] == "DE"

    def test_location_filter_region(self):
        payload = {"jobs": [
            {"id": 1, "title": "DE", "location": {"name": "Berlin, Germany"},
             "absolute_url": "x1"},
            {"id": 2, "title": "AT", "location": {"name": "Vienna, Austria"},
             "absolute_url": "x2"},
            {"id": 3, "title": "FR", "location": {"name": "Paris, France"},
             "absolute_url": "x3"},
        ]}
        sc = GreenhouseScraper(session=_mock_session(payload))
        jobs = sc.fetch_jobs(
            "https://job-boards.greenhouse.io/x",
            location_filter=["DACH"],
        )
        assert {j["title"] for j in jobs} == {"DE", "AT"}

    def test_http_error_returns_empty(self):
        from requests.exceptions import RequestException
        sess = MagicMock()
        sess.get.side_effect = RequestException("boom")
        sess.headers = {}
        sc = GreenhouseScraper(session=sess)
        assert sc.fetch_jobs("https://job-boards.greenhouse.io/x") == []
