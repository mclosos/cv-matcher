"""
hh.ru scraper — uses their public API.
Works with URLs like https://hh.ru/vacancies/qa-engineer?area=1
"""

import time
import random
import requests
from urllib.parse import urlparse, parse_qs


HEADERS = {
    "User-Agent": "cv-matcher/1.0 (job search tool)",
    "HH-User-Agent": "cv-matcher/1.0 (vladimir.gvarianashvili@gmail.com)",
}

API_BASE = "https://api.hh.ru/vacancies"


class HHRuScraper:

    def fetch_jobs(self, url: str, max_pages: int = 3) -> list[dict]:
        # hh.ru has a proper public API — much cleaner than scraping
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)

        # Extract search params from URL or use defaults
        area = qs.get("area", ["1"])[0]  # 1 = Moscow, 2 = SPb, 113 = Russia
        text = qs.get("text", [""])[0]

        jobs = []
        per_page = 20

        for page in range(max_pages):
            params = {
                "text": text,
                "area": area,
                "per_page": per_page,
                "page": page,
                "only_with_salary": "false",
            }
            try:
                resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=15)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                print(f"[HHRuScraper] Error page {page}: {e}")
                break

            items = data.get("items", [])
            if not items:
                break

            for item in items:
                snippet = item.get("snippet", {})
                description = f"{snippet.get('requirement', '')} {snippet.get('responsibility', '')}"

                jobs.append({
                    "title": item.get("name", ""),
                    "url": item.get("alternate_url", ""),
                    "company": item.get("employer", {}).get("name", ""),
                    "location": item.get("area", {}).get("name", ""),
                    "description": description[:3000],
                })

            sleep_time = random.uniform(1.5, 3.0)
            print(f"[HHRuScraper] Page {page+1} done ({len(items)} jobs). Sleeping {sleep_time:.1f}s...")
            time.sleep(sleep_time)

            if len(items) < per_page:
                break

        print(f"[HHRuScraper] Total: {len(jobs)}")
        return jobs
