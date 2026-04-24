"""
Amazon Jobs scraper.

Handles two URL formats:
  1. Search URL:  https://www.amazon.jobs/de/search?base_query=SDET&loc_query=...
  2. Location URL: https://www.amazon.jobs/content/de/locations/germany/berlin

Both are mapped to the JSON search API: /en/search.json
"""

import time
import random
import re
import json
import requests
from urllib.parse import urlparse, parse_qs


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,de;q=0.8",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://www.amazon.jobs/",
}

BASE_SEARCH_URL = "https://www.amazon.jobs/en/search.json"
BASE_JOB_URL = "https://www.amazon.jobs"

# Map location URL slugs → human-readable loc_query values
LOCATION_SLUG_MAP = {
    "germany/berlin": "Berlin, Berlin, DEU",
    "germany/munich": "Munich, Bavaria, DEU",
    "germany/hamburg": "Hamburg, Hamburg, DEU",
    "germany": "Germany",
    "united-states": "United States",
    "united-kingdom": "United Kingdom",
}


def _parse_url(url: str) -> dict:
    """
    Extract search params from any amazon.jobs URL format.
    Returns a dict suitable for passing to the search API.
    """
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)

    def first(key, default=""):
        return qs.get(key, [default])[0]

    params = {
        "base_query":       first("base_query"),
        "loc_query":        first("loc_query"),
        "latitude":         first("latitude"),
        "longitude":        first("longitude"),
        "loc_group_id":     first("loc_group_id"),
        "invalid_location": first("invalid_location", "false"),
        "country":          first("country"),
        "city":             first("city"),
        "zip_code":         first("zip_code"),
        "sort":             first("sort", "relevant"),
    }

    # Handle /content/de/locations/germany/berlin style URL
    if not params["loc_query"]:
        loc_match = re.search(r"/locations/(.+?)(?:\?|$)", parsed.path)
        if loc_match:
            slug = loc_match.group(1).rstrip("/")
            params["loc_query"] = LOCATION_SLUG_MAP.get(slug, slug.replace("-", " ").title())

    # Pass through array params (categories, job types etc.)
    for array_key in ["category[]", "schedule_type_id[]", "employee_class[]",
                      "normalized_location[]", "job_function_id[]", "business_category[]"]:
        values = qs.get(array_key, [])
        if values:
            params[array_key] = values

    return params


class AmazonJobsScraper:

    def fetch_jobs(self, url: str, max_pages: int = 4) -> list[dict]:
        base_params = _parse_url(url)
        page_size = 10
        jobs = []
        offset = 0

        print(f"[AmazonScraper] Query: '{base_params.get('base_query')}' | "
              f"Location: '{base_params.get('loc_query')}'")

        for page in range(max_pages):
            params = {
                **base_params,
                "offset": offset,
                "result_limit": page_size,
            }

            try:
                resp = requests.get(
                    BASE_SEARCH_URL,
                    params=params,
                    headers=HEADERS,
                    timeout=20,
                )
                print(f"[AmazonScraper] HTTP {resp.status_code} | URL: {resp.url}")

                if resp.status_code == 403:
                    print("[AmazonScraper] 403 Forbidden — Amazon may be blocking the request. "
                          "Try again later or use a different network.")
                    break

                resp.raise_for_status()

            except requests.RequestException as e:
                print(f"[AmazonScraper] Request error on page {page+1}: {e}")
                break

            # Debug: log raw response snippet
            raw = resp.text
            print(f"[AmazonScraper] Response length: {len(raw)} chars | "
                  f"Preview: {raw[:200]}")

            try:
                data = resp.json()
            except json.JSONDecodeError as e:
                print(f"[AmazonScraper] JSON parse error: {e}")
                print(f"[AmazonScraper] Raw response: {raw[:500]}")
                break

            # Amazon API can return jobs under different keys
            hits = (
                data.get("jobs") or
                data.get("jobResults") or
                data.get("results") or
                []
            )
            total = data.get("hits", data.get("total", "?"))
            print(f"[AmazonScraper] Page {page+1}: {len(hits)} jobs returned (total available: {total})")

            if not hits:
                print(f"[AmazonScraper] Full response keys: {list(data.keys())}")
                break

            for job in hits:
                # Amazon has used different field names across API versions
                job_id = (
                    job.get("id_icims") or
                    job.get("jobId") or
                    job.get("requisitionId") or
                    ""
                )
                title = (
                    job.get("title") or
                    job.get("jobTitle") or
                    "Unknown Title"
                )
                location = (
                    job.get("location") or
                    job.get("city") or
                    job.get("normalizedLocation") or
                    ""
                )

                # Combine all text fields for matching.
                # Some fields (e.g. "responsibilities") can be a dict or list
                # in certain API responses — flatten everything to str safely.
                def to_str(val) -> str:
                    if not val:
                        return ""
                    if isinstance(val, str):
                        return val
                    if isinstance(val, list):
                        return " ".join(to_str(v) for v in val)
                    if isinstance(val, dict):
                        return " ".join(to_str(v) for v in val.values())
                    return str(val)

                desc_parts = [
                    job.get("description", ""),
                    job.get("basic_qualifications", ""),
                    job.get("preferred_qualifications", ""),
                    job.get("responsibilities", ""),
                    job.get("job_category", ""),
                    job.get("team", ""),
                ]
                full_desc = " ".join(to_str(p) for p in desc_parts if p)

                # Build job URL — try multiple ID field patterns
                if job_id:
                    job_url = f"{BASE_JOB_URL}/en/jobs/{job_id}"
                else:
                    job_url = job.get("jobUrl", "") or job.get("url", "") or url

                jobs.append({
                    "title": title,
                    "url": job_url,
                    "company": "Amazon",
                    "location": location,
                    "description": full_desc[:3000],
                })

            offset += page_size

            sleep_time = random.uniform(2.5, 4.5)
            print(f"[AmazonScraper] Sleeping {sleep_time:.1f}s before next page...")
            time.sleep(sleep_time)

            if len(hits) < page_size:
                print("[AmazonScraper] Last page reached.")
                break

        print(f"[AmazonScraper] Done. Total jobs collected: {len(jobs)}")
        return jobs
