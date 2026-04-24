"""Tests for scrapers/_filter.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from scrapers._filter import (
    filter_jobs, extract_countries, is_remote, job_country_codes,
)


def J(**kw):
    """Tiny job-dict factory with sensible defaults."""
    base = {"title": "X", "url": "http://x", "company": "X",
            "location": "", "description": ""}
    base.update(kw)
    return base


class TestExtractCountries:
    def test_simple(self):
        assert extract_countries("Berlin, Germany") == {"de"}

    def test_multi(self):
        out = extract_countries("Berlin, Germany / Vienna, Austria")
        assert {"de", "at"} <= out

    def test_alpha_codes(self):
        # Word-boundary protected: standalone "DE" should match
        assert "de" in extract_countries("Office: DE")

    def test_local_names(self):
        assert "de" in extract_countries("Standort: Deutschland")
        assert "at" in extract_countries("Sitz: Österreich")

    def test_empty(self):
        assert extract_countries("") == set()
        assert extract_countries(None) == set()

    def test_no_false_match_inside_word(self):
        # "depending" should not match "de" because of word boundaries
        assert "de" not in extract_countries("depending")


class TestIsRemote:
    def test_remote(self):
        assert is_remote("Remote position")
        assert is_remote("100% remote")
        assert is_remote("Fully remote team")
        assert is_remote("Work from home")
        assert is_remote("WFH friendly")

    def test_not_remote(self):
        assert not is_remote("On-site in Berlin")
        assert not is_remote("Hybrid 3 days office")
        assert not is_remote("")
        assert not is_remote(None)


class TestJobCountryCodes:
    def test_from_location(self):
        job = J(location="Berlin, Germany")
        assert job_country_codes(job) == {"de"}

    def test_from_country_field(self):
        job = J(country="DEU")
        assert job_country_codes(job) == {"de"}

    def test_from_description_fallback(self):
        job = J(description="We are hiring in Lyon, France")
        assert job_country_codes(job) == {"fr"}

    def test_location_takes_precedence(self):
        # If both fields agree, only one country should be reported
        job = J(country="Germany", location="Berlin, Germany")
        assert job_country_codes(job) == {"de"}

    def test_empty(self):
        assert job_country_codes(J()) == set()


class TestFilterJobs:
    def test_no_filter_passes_through(self):
        jobs = [J(title="A"), J(title="B")]
        assert filter_jobs(jobs, None) == jobs
        assert filter_jobs(jobs, []) == jobs

    def test_filter_by_country(self):
        jobs = [
            J(title="A", location="Berlin, Germany"),
            J(title="B", location="Paris, France"),
        ]
        out = filter_jobs(jobs, ["Germany"])
        assert len(out) == 1 and out[0]["title"] == "A"

    def test_filter_by_region_dach(self):
        jobs = [
            J(title="DE", location="Berlin, Germany"),
            J(title="AT", location="Vienna, Austria"),
            J(title="CH", location="Zurich, Switzerland"),
            J(title="FR", location="Paris, France"),
        ]
        out = filter_jobs(jobs, ["DACH"])
        titles = {j["title"] for j in out}
        assert titles == {"DE", "AT", "CH"}

    def test_remote_token(self):
        jobs = [
            J(title="DE", location="Berlin, Germany"),
            J(title="REM", location="Remote", description="100% remote position"),
        ]
        out = filter_jobs(jobs, ["DACH", "remote"])
        titles = {j["title"] for j in out}
        assert "DE" in titles and "REM" in titles

    def test_remote_alone_drops_geo(self):
        jobs = [
            J(title="DE", location="Berlin, Germany"),
            J(title="REM", location="Remote / EU", description="100% remote"),
        ]
        out = filter_jobs(jobs, ["remote"])
        # Both jobs *could* match because "EU" parses out as remote+countries.
        # But strictly: filter has only "remote" token, no countries → only
        # genuinely-remote jobs pass.
        titles = {j["title"] for j in out}
        assert "REM" in titles
        assert "DE" not in titles

    def test_unknown_token_keeps_unparseable(self):
        jobs = [
            J(title="DE",  location="Berlin, Germany"),
            J(title="UNK", location="Mars Headquarters"),
        ]
        out = filter_jobs(jobs, ["Germany", "any"])
        titles = {j["title"] for j in out}
        assert {"DE", "UNK"} == titles

    def test_multi_location_job_matches_either(self):
        # Job posting in two countries — should match a filter for either
        jobs = [J(title="DUAL", location="Berlin, Germany / Vienna, Austria")]
        assert filter_jobs(jobs, ["Germany"]) == jobs
        assert filter_jobs(jobs, ["Austria"]) == jobs

    def test_filter_with_only_unknown_value_keeps_all(self):
        # User typed "narnia" only → not meaningful → don't accidentally
        # drop everything. Be safe → return jobs as-is.
        jobs = [J(title="A", location="Berlin, Germany"),
                J(title="B", location="Tokyo, Japan")]
        assert filter_jobs(jobs, ["narnia"]) == jobs

    def test_alpha2_code_filter(self):
        jobs = [J(title="DE", location="Germany"),
                J(title="FR", location="France")]
        out = filter_jobs(jobs, ["DE"])
        assert len(out) == 1 and out[0]["title"] == "DE"
