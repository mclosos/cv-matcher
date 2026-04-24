"""Scraper registry — domain pattern → scraper class."""

from scrapers.amazon_jobs import AmazonJobsScraper
from scrapers.apple_jobs  import AppleJobsScraper
from scrapers.wttj        import WTTJScraper

SCRAPERS = [
    ("amazon.jobs",              AmazonJobsScraper, "Amazon Jobs",          "amazon"),
    ("jobs.apple.com",           AppleJobsScraper,  "Apple Jobs",           "apple"),
    ("welcometothejungle.com",   WTTJScraper,       "Welcome to the Jungle","wttj"),
    ("otta.com",                 WTTJScraper,       "Otta (WTTJ)",          "wttj"),
]

SUPPORTED_SITES = [
    {"pattern": "amazon.jobs",            "name": "Amazon Jobs",           "icon": "amazon",
     "example_url": "https://www.amazon.jobs/de/search?base_query=SDET"},
    {"pattern": "jobs.apple.com",         "name": "Apple Jobs",            "icon": "apple",
     "example_url": "https://jobs.apple.com/en-us/search?location=germany-DEU"},
    {"pattern": "welcometothejungle.com", "name": "Welcome to the Jungle", "icon": "wttj",
     "example_url": "https://app.welcometothejungle.com/jobs/search?query=SDET+Berlin"},
]


def get_scraper(url: str):
    url_lower = url.lower()
    for pattern, cls, *_ in SCRAPERS:
        if pattern in url_lower:
            return cls()
    return None


def detect_site(url: str) -> dict | None:
    url_lower = url.lower()
    for site in SUPPORTED_SITES:
        if site["pattern"] in url_lower:
            return site
    return None
