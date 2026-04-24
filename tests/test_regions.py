"""Tests for scrapers/regions.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from scrapers.regions import (
    normalize_country, normalize_region, countries_in_region,
    expand_filter, search_locations, pretty_name,
    all_countries, all_regions, COUNTRIES, REGIONS,
)


class TestNormalizeCountry:
    def test_native_name(self):
        assert normalize_country("Germany") == "de"
        assert normalize_country("France") == "fr"

    def test_local_name(self):
        assert normalize_country("Deutschland") == "de"
        assert normalize_country("Österreich") == "at"
        assert normalize_country("España") == "es"
        assert normalize_country("Suomi") == "fi"

    def test_alpha2(self):
        assert normalize_country("DE") == "de"
        assert normalize_country("us") == "us"
        assert normalize_country("Gb") == "gb"

    def test_alpha3(self):
        assert normalize_country("DEU") == "de"
        assert normalize_country("USA") == "us"
        assert normalize_country("GBR") == "gb"

    def test_uk_aliases(self):
        # UK has many synonyms
        for name in ("UK", "United Kingdom", "Great Britain", "Britain", "England"):
            assert normalize_country(name) == "gb"

    def test_unknown(self):
        assert normalize_country("Atlantis") is None
        assert normalize_country("") is None
        assert normalize_country(None) is None

    def test_whitespace_and_case(self):
        assert normalize_country("  Germany  ") == "de"
        assert normalize_country("germany") == "de"
        assert normalize_country("GERMANY") == "de"


class TestNormalizeRegion:
    def test_canonical(self):
        assert normalize_region("DACH") == "dach"
        assert normalize_region("EU") == "eu"
        assert normalize_region("EMEA") == "emea"

    def test_aliases(self):
        assert normalize_region("scandinavia") == "nordics"
        assert normalize_region("baltic states") == "baltics"
        assert normalize_region("european union") == "eu"
        assert normalize_region("oceania") == "anz"
        assert normalize_region("latin america") == "latam"

    def test_unknown(self):
        assert normalize_region("middle earth") is None
        assert normalize_region(None) is None


class TestCountriesInRegion:
    def test_dach(self):
        assert sorted(countries_in_region("DACH")) == ["at", "ch", "de"]

    def test_benelux(self):
        assert sorted(countries_in_region("benelux")) == ["be", "lu", "nl"]

    def test_nordics(self):
        assert sorted(countries_in_region("nordics")) == ["dk", "fi", "is", "no", "se"]

    def test_eu_size(self):
        assert len(countries_in_region("eu")) == 27

    def test_unknown(self):
        assert countries_in_region("narnia") == []


class TestExpandFilter:
    def test_single_country(self):
        assert expand_filter(["France"]) == {"fr"}

    def test_single_region(self):
        assert expand_filter(["DACH"]) == {"de", "at", "ch"}

    def test_mixed(self):
        result = expand_filter(["DACH", "France"])
        assert result == {"de", "at", "ch", "fr"}

    def test_alpha_codes(self):
        assert expand_filter(["DE", "USA"]) == {"de", "us"}

    def test_empty(self):
        assert expand_filter([]) == set()
        assert expand_filter(None) == set()

    def test_unknown_silently_ignored(self):
        result = expand_filter(["DACH", "narnia", "France"])
        assert result == {"de", "at", "ch", "fr"}

    def test_region_takes_precedence_over_country(self):
        # Should not match a country that happens to share an abbreviation
        result = expand_filter(["EU"])
        assert "fr" in result and "de" in result and len(result) == 27


class TestSearchLocations:
    def test_empty_returns_everything_capped(self):
        results = search_locations("", limit=100)
        assert len(results) > 0
        # Regions should come first
        assert results[0]["type"] == "region"

    def test_dach_finds_region(self):
        results = search_locations("dach")
        assert any(r["type"] == "region" and r["code"] == "dach" for r in results)

    def test_germany_finds_country(self):
        results = search_locations("germany")
        assert any(r["type"] == "country" and r["code"] == "de" for r in results)

    def test_alias_search(self):
        results = search_locations("deutschland")
        assert any(r["code"] == "de" for r in results)

    def test_limit(self):
        results = search_locations("", limit=5)
        assert len(results) <= 5

    def test_partial(self):
        results = search_locations("fra")
        codes = {r["code"] for r in results}
        assert "fr" in codes


class TestPrettyName:
    def test_known(self):
        assert pretty_name("de") == "Germany"
        assert pretty_name("us") == "United States"

    def test_unknown_uppercased(self):
        assert pretty_name("xx") == "XX"

    def test_empty(self):
        assert pretty_name("") == ""


class TestCatalogues:
    def test_all_countries_structure(self):
        items = all_countries()
        assert len(items) == len(COUNTRIES)
        assert all("code" in i and "name" in i for i in items)

    def test_all_regions_structure(self):
        items = all_regions()
        assert len(items) == len(REGIONS)
        for i in items:
            assert "code" in i and "name" in i and "countries" in i
            assert isinstance(i["countries"], list)
            assert len(i["countries"]) > 0
