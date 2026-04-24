"""
Apple Jobs scraper — HTML scraping fallback.

Apple's private JSON API (/api/role/search) redirects to 404/pagenotfound.
This scraper fetches the public search HTML pages directly, extracting job
cards from the rendered markup with pagination support.

URL formats supported:
  https://jobs.apple.com/en-us/search?location=germany-DEU
  https://jobs.apple.com/de-de/search?location=germany-DEU
  https://jobs.apple.com/en-us/search?team=apps-and-frameworks-SFTWR-AF
  https://jobs.apple.com/en-us/search  (all jobs)

Pagination: Apple uses ?page=N (1-based).
Polite: random sleep 3–6s between pages.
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

BASE = "https://jobs.apple.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept":          "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT":             "1",
    "Referer":         "https://jobs.apple.com/",
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def _build_page_url(base_url: str, page: int) -> str:
    """Add or replace ?page=N in the URL."""
    parsed = urlparse(base_url)
    qs = parse_qs(parsed.query, keep_blank_values=True)
    if page > 1:
        qs["page"] = [str(page)]
    elif "page" in qs:
        del qs["page"]
    new_query = urlencode({k: v[0] for k, v in qs.items()})
    return urlunparse(parsed._replace(query=new_query))


def _extract_jobs_from_html(html: str, source_url: str) -> list[dict]:
    """
    Parse Apple jobs search results page.
    Apple renders job cards server-side — structure as of 2025.
    """
    soup = BeautifulSoup(html, "lxml")
    jobs = []

    # ── Strategy 1: JSON-LD structured data ──────────────────────────────────
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
            if isinstance(data, list):
                items = data
            elif data.get("@type") == "ItemList":
                items = data.get("itemListElement", [])
            else:
                items = [data]

            for item in items:
                posting = item.get("item", item)
                if posting.get("@type") != "JobPosting":
                    continue
                desc_html = posting.get("description", "")
                desc_text = BeautifulSoup(desc_html, "lxml").get_text(" ", strip=True)
                loc = posting.get("jobLocation") or {}
                if isinstance(loc, list): loc = loc[0] if loc else {}
                addr = loc.get("address", {}) if isinstance(loc, dict) else {}
                location = (
                    addr.get("addressLocality", "") or
                    addr.get("addressRegion", "") or
                    addr.get("addressCountry", "")
                ) if isinstance(addr, dict) else str(addr)

                jobs.append({
                    "title":       posting.get("title", ""),
                    "company":     "Apple",
                    "location":    location,
                    "description": desc_text[:5000],
                    "url":         posting.get("url", source_url),
                })
        except Exception:
            pass

    if jobs:
        log.info(f"[AppleScraper] JSON-LD: {len(jobs)} jobs")
        return jobs

    # ── Strategy 2: HTML card selectors ──────────────────────────────────────
    # Apple's DOM as of 2024-2025: table-based or div-based listing
    # Try multiple selector patterns for resilience

    card_selectors = [
        "table#main tr[id]",           # table row with id
        "div.table-col-3",             # 3-column flex layout
        "li[class*='search-result']",  # list items
        "div[class*='job-tile']",      # tile layout
        "div[class*='jobTile']",
        "div.role-summary",
        "[data-job-id]",
        "[data-testid*='job']",
        "tbody tr",                     # simple table
    ]

    card_els = []
    for sel in card_selectors:
        found = soup.select(sel)
        if found:
            card_els = found
            log.info(f"[AppleScraper] Cards via '{sel}': {len(found)}")
            break

    for card in card_els:
        # Title
        title = ""
        for t_sel in ["a[href*='/details/']", ".table-col-1 a", "h2 a", "h3 a",
                      ".job-title a", "a.link-block", "a[class*='title']"]:
            el = card.select_one(t_sel)
            if el:
                title = el.get_text(strip=True)
                href  = el.get("href", "")
                job_url = (BASE + href) if href.startswith("/") else href or source_url
                break
        else:
            # Fallback: first anchor
            a = card.find("a", href=True)
            if a:
                title   = a.get_text(strip=True)
                href    = a["href"]
                job_url = (BASE + href) if href.startswith("/") else href
            else:
                continue

        if not title:
            continue

        # Location
        location = ""
        for l_sel in [".table-col-2", ".location", "[class*='location']",
                      ".job-location", "td:nth-child(2)"]:
            el = card.select_one(l_sel)
            if el:
                location = el.get_text(strip=True)
                break

        # Team / description
        desc = ""
        for d_sel in [".table-col-3", ".team", "[class*='team']",
                      ".job-description", "td:nth-child(3)"]:
            el = card.select_one(d_sel)
            if el:
                desc = el.get_text(" ", strip=True)
                break

        jobs.append({
            "title":       title,
            "company":     "Apple",
            "location":    location,
            "description": desc[:2000],
            "url":         job_url,
        })

    if jobs:
        log.info(f"[AppleScraper] HTML cards: {len(jobs)} jobs")
        return jobs

    # ── Strategy 3: Any link to /details/ ────────────────────────────────────
    seen = set()
    for a in soup.find_all("a", href=re.compile(r"/details/\d+")):
        href  = a["href"]
        title = a.get_text(strip=True)
        if not title or href in seen:
            continue
        seen.add(href)
        job_url = (BASE + href) if href.startswith("/") else href
        # Try to get parent container text as description
        parent = a.find_parent(["tr", "li", "div"])
        desc   = parent.get_text(" ", strip=True)[:1000] if parent else ""
        jobs.append({
            "title":       title,
            "company":     "Apple",
            "location":    "",
            "description": desc,
            "url":         job_url,
        })

    log.info(f"[AppleScraper] Link-fallback: {len(jobs)} jobs")
    return jobs


def _has_next_page(soup: BeautifulSoup) -> bool:
    """Check if a 'next page' control exists."""
    # Common patterns for next-page indicators
    for sel in [
        "a[aria-label*='Next']",
        "a.next-page",
        "a[rel='next']",
        "[class*='pagination'] a:last-child",
        "a[class*='next']",
        ".page-next",
        "button[aria-label*='Next']",
    ]:
        el = soup.select_one(sel)
        if el and not el.get("disabled") and not el.get("aria-disabled"):
            return True

    # Also check if current page number < total pages
    # Apple often shows "Viewing X–Y of Z results"
    text = soup.get_text()
    m = re.search(r"Viewing\s+\d+[–\-]\d+\s+of\s+(\d+)", text)
    if m:
        total = int(m.group(1))
        cur_m = re.search(r"Viewing\s+\d+[–\-](\d+)\s+of", text)
        if cur_m and int(cur_m.group(1)) < total:
            return True

    return False


class AppleJobsScraper:

    def fetch_jobs(self, url: str, max_pages: int = 5) -> list[dict]:
        # Normalise: force en-us locale for consistency
        parsed = urlparse(url)
        path   = re.sub(r"^/[a-z]{2}-[a-z]{2}/", "/en-us/", parsed.path)
        url    = urlunparse(parsed._replace(path=path))

        log.info(f"[AppleScraper] Starting HTML scrape: {url}")
        jobs = []

        for page_num in range(1, max_pages + 1):
            page_url = _build_page_url(url, page_num)
            log.info(f"[AppleScraper] Page {page_num}: {page_url}")

            try:
                resp = SESSION.get(page_url, timeout=25)
                log.info(f"[AppleScraper] HTTP {resp.status_code} | {len(resp.text)} bytes")
            except requests.RequestException as e:
                log.error(f"[AppleScraper] Request failed: {e}")
                break

            if resp.status_code == 404:
                log.warning("[AppleScraper] 404 — stopping")
                break
            if not resp.ok:
                log.warning(f"[AppleScraper] Non-OK {resp.status_code}")
                break

            # Debug: log first 500 chars of HTML to help diagnose selector issues
            if page_num == 1:
                log.info(f"[AppleScraper] HTML preview: {resp.text[:500]}")

            page_jobs = _extract_jobs_from_html(resp.text, page_url)
            jobs.extend(page_jobs)
            log.info(f"[AppleScraper] Page {page_num}: +{len(page_jobs)} jobs (total {len(jobs)})")

            if not page_jobs:
                log.info("[AppleScraper] No jobs on this page — stopping")
                break

            soup = BeautifulSoup(resp.text, "lxml")
            if not _has_next_page(soup):
                log.info("[AppleScraper] No next page indicator — stopping")
                break

            sleep_t = random.uniform(3.0, 6.0)
            log.info(f"[AppleScraper] Sleeping {sleep_t:.1f}s…")
            time.sleep(sleep_t)

        log.info(f"[AppleScraper] Done. Total: {len(jobs)}")
        return jobs
