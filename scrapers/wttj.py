"""
scrapers/wttj.py
══════════════════════════════════════════════════════════════════
Welcome to the Jungle (formerly Otta) scraper.

URL formats:
  https://app.welcometothejungle.com/jobs?query=SDET&where=Germany
  https://app.welcometothejungle.com/companies/kraken/jobs

WTTJ renders React SPA — but includes JSON-LD and structured
skill tags in the HTML for crawlers. We extract:
  - Technologies listed as badges (Python, Go, Rust…)
  - Skill requirements from the description
  - Seniority level
"""

import re
import time
import random
import json
import logging
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

BASE     = "https://app.welcometothejungle.com"
API_BASE = "https://api.welcometothejungle.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept":          "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer":         BASE,
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def _parse_wttj_page(html: str, source_url: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    jobs = []

    # ── Strategy 1: JSON-LD JobPosting ────────────────────────────────────────
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
            items = data if isinstance(data, list) else [data]
            for item in items:
                if item.get("@type") != "JobPosting":
                    continue
                desc_raw = item.get("description", "")
                desc     = BeautifulSoup(desc_raw, "lxml").get_text(" ", strip=True)
                loc_raw  = item.get("jobLocation", {})
                if isinstance(loc_raw, list): loc_raw = loc_raw[0] if loc_raw else {}
                addr     = loc_raw.get("address", {}) if isinstance(loc_raw, dict) else {}
                location = addr.get("addressLocality", "") if isinstance(addr, dict) else ""

                # Extract technology tags from markup near the job (injected by WTTJ)
                tech_tags = _extract_tech_tags(soup)

                jobs.append({
                    "title":       item.get("title", ""),
                    "company":     item.get("hiringOrganization", {}).get("name", ""),
                    "location":    location,
                    "description": desc[:5000],
                    "url":         item.get("url", source_url),
                    "tech_tags":   tech_tags,
                })
        except Exception:
            pass

    if jobs:
        return jobs

    # ── Strategy 2: HTML card selectors ───────────────────────────────────────
    # WTTJ SPA card patterns
    card_selectors = [
        "[data-testid='job-card']",
        "li[class*='JobCard']",
        "article[class*='job']",
        "div[class*='sc-'] a[href*='/jobs/']",  # styled-components
    ]
    seen_hrefs = set()
    for sel in card_selectors:
        cards = soup.select(sel)
        if not cards:
            continue
        for card in cards:
            a = card.select_one("a[href*='/jobs/']") or card if card.name == "a" else None
            if not a:
                continue
            href = a.get("href", "")
            if href in seen_hrefs:
                continue
            seen_hrefs.add(href)
            title = (
                card.select_one("h3, h2, [class*='title'], [class*='Title']")
                or a
            )
            title_text = title.get_text(strip=True) if title else ""
            if not title_text:
                continue
            job_url = (BASE + href) if href.startswith("/") else href
            tech = _extract_tech_tags(card)
            jobs.append({
                "title":       title_text,
                "company":     "Unknown",
                "location":    "",
                "description": card.get_text(" ", strip=True)[:2000],
                "url":         job_url,
                "tech_tags":   tech,
            })
        if jobs:
            break

    # ── Strategy 3: Any link to /jobs/<slug> ──────────────────────────────────
    if not jobs:
        for a in soup.find_all("a", href=re.compile(r"/jobs/[a-zA-Z0-9]")):
            href  = a["href"]
            title = a.get_text(strip=True)
            if not title or href in seen_hrefs:
                continue
            seen_hrefs.add(href)
            job_url = (BASE + href) if href.startswith("/") else href
            jobs.append({
                "title":       title,
                "company":     "",
                "location":    "",
                "description": "",
                "url":         job_url,
                "tech_tags":   [],
            })

    return jobs


def _extract_tech_tags(soup_or_tag) -> list[str]:
    """
    WTTJ displays skill/tech tags as styled spans/badges.
    Try several selector patterns.
    """
    selectors = [
        "[class*='tag'] span",
        "[class*='Tag'] span",
        "[class*='skill']",
        "[class*='technology']",
        "[class*='badge']",
        "ul[class*='tag'] li",
    ]
    tags = []
    for sel in selectors:
        els = soup_or_tag.select(sel)
        if els:
            for el in els:
                t = el.get_text(strip=True)
                if t and 2 <= len(t) <= 40:
                    tags.append(t)
            if tags:
                break
    return list(dict.fromkeys(tags))   # deduplicate preserving order


class WTTJScraper:

    def fetch_jobs(self, url: str, max_pages: int = 4) -> list[dict]:
        log.info(f"[WTTJScraper] Starting: {url}")
        jobs = []

        for page in range(1, max_pages + 1):
            parsed = urlparse(url)
            qs     = parse_qs(parsed.query, keep_blank_values=True)
            if page > 1:
                qs["page"] = [str(page)]
            page_url = urlunparse(parsed._replace(
                query=urlencode({k: v[0] for k, v in qs.items()})
            ))

            try:
                resp = SESSION.get(page_url, timeout=25)
                log.info(f"[WTTJScraper] HTTP {resp.status_code} | {len(resp.text)} bytes")
            except requests.RequestException as e:
                log.error(f"[WTTJScraper] Request error: {e}")
                break

            if not resp.ok:
                break

            page_jobs = _parse_wttj_page(resp.text, page_url)
            log.info(f"[WTTJScraper] Page {page}: {len(page_jobs)} jobs")
            jobs.extend(page_jobs)

            if not page_jobs:
                break

            # Check for next page
            soup = BeautifulSoup(resp.text, "lxml")
            has_next = bool(soup.select_one(
                "a[aria-label*='Next'], a[rel='next'], [class*='next-page'], button[aria-label*='next']"
            ))
            if not has_next and page > 1:
                break

            time.sleep(random.uniform(3.0, 5.5))

        log.info(f"[WTTJScraper] Done. Total: {len(jobs)}")
        # Merge tech_tags into description for scorer
        for job in jobs:
            tags = job.pop("tech_tags", [])
            if tags:
                job["description"] = f"{' '.join(tags)} {job.get('description','')}"
        return jobs
