"""
LinkedIn Jobs scraper.
Works with URLs like https://www.linkedin.com/jobs/search/?location=Berlin
NOTE: LinkedIn heavily rate-limits and requires auth for most endpoints.
This uses the public HTML search page — results may be limited.
"""

import time
import random
import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, parse_qs, urlencode


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"


class LinkedInScraper:

    def fetch_jobs(self, url: str, max_pages: int = 3) -> list[dict]:
        # Extract location from URL if present
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        location = qs.get("location", ["Berlin"])[0]
        keywords = qs.get("keywords", [""])[0]

        jobs = []
        start = 0
        page_size = 25

        for page in range(max_pages):
            params = {
                "keywords": keywords,
                "location": location,
                "start": start,
                "count": page_size,
            }
            try:
                resp = requests.get(SEARCH_URL, params=params, headers=HEADERS, timeout=15)
                resp.raise_for_status()
                soup = BeautifulSoup(resp.text, "html.parser")
            except Exception as e:
                print(f"[LinkedInScraper] Error page {page}: {e}")
                break

            cards = soup.select("li")
            if not cards:
                break

            for card in cards:
                title_el = card.select_one(".base-search-card__title")
                company_el = card.select_one(".base-search-card__subtitle")
                location_el = card.select_one(".job-search-card__location")
                link_el = card.select_one("a.base-card__full-link")

                if not title_el:
                    continue

                jobs.append({
                    "title": title_el.get_text(strip=True),
                    "url": link_el["href"].split("?")[0] if link_el else url,
                    "company": company_el.get_text(strip=True) if company_el else "",
                    "location": location_el.get_text(strip=True) if location_el else location,
                    "description": "",  # Would require fetching each job page
                })

            start += page_size
            sleep_time = random.uniform(3.0, 6.0)
            print(f"[LinkedInScraper] Page {page+1} done. Sleeping {sleep_time:.1f}s...")
            time.sleep(sleep_time)

        print(f"[LinkedInScraper] Total jobs fetched: {len(jobs)}")
        return jobs
