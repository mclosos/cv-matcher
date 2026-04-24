"""
scrapers/greenhouse.py
══════════════════════════════════════════════════════════════════
Universal scraper for any Greenhouse-hosted job board.

Greenhouse exposes a free, no-auth JSON API for every board:
  https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true
  https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{id}

Supported user-facing URLs (all resolved to the same API call):
  https://boards.greenhouse.io/{slug}                       # classic
  https://boards.greenhouse.io/{slug}/jobs/{id}             # classic detail
  https://job-boards.greenhouse.io/{slug}                   # new
  https://job-boards.greenhouse.io/{slug}/jobs/{id}         # new detail
  https://job-boards.eu.greenhouse.io/{slug}                # EU region
  https://job-boards.eu.greenhouse.io/{slug}/jobs/{id}      # EU detail
  https://{slug}.greenhouse.io                              # legacy custom

ONE scraper covers every company that uses Greenhouse — usually
hundreds.
"""

from __future__ import annotations
import re
import json
import logging
from typing import Iterable
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from scrapers._filter import filter_jobs

log = logging.getLogger(__name__)

API_BASE = "https://boards-api.greenhouse.io/v1/boards"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}

_RESERVED_SUBS = {"boards", "job-boards", "boards-api", "boards-eu",
                  "www", "api"}


def _extract_board_slug(url: str) -> tuple[str | None, str | None]:
    """Return (board_slug, job_id) extracted from any supported URL."""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path.strip("/")

    if "greenhouse.io" not in host:
        return None, None

    if host.startswith(("boards.", "job-boards.")):
        parts = path.split("/") if path else []
        if not parts or not parts[0]:
            return None, None
        slug = parts[0]
        job_id = None
        if len(parts) >= 3 and parts[1] == "jobs":
            job_id = parts[2].split("?")[0]
        return slug, job_id

    if host.endswith(".greenhouse.io"):
        slug = host.split(".")[0]
        if slug in _RESERVED_SUBS:
            return None, None
        m = re.search(r"/jobs/(\d+)", parsed.path)
        return slug, (m.group(1) if m else None)

    return None, None


def _strip_html(html: str) -> str:
    if not html:
        return ""
    return BeautifulSoup(html, "lxml").get_text(" ", strip=True)


def _normalise_job(job: dict, slug: str) -> dict:
    """
    Convert a raw Greenhouse JSON job into the project-wide job dict shape.

    Greenhouse `job` schema (the bits we care about):
      id, title, location: {name}, content (HTML, only with ?content=true),
      absolute_url, departments: [{name}], offices: [{name, location}]
    """
    location = ""
    loc_obj  = job.get("location") or {}
    if isinstance(loc_obj, dict):
        location = (loc_obj.get("name") or "").strip()
    elif isinstance(loc_obj, str):
        location = loc_obj.strip()

    if not location and job.get("offices"):
        names = [o.get("name", "") for o in job["offices"] if isinstance(o, dict)]
        location = " / ".join(n for n in names if n)

    raw_html    = job.get("content") or ""
    description = _strip_html(raw_html)
    departments = ", ".join(
        d.get("name", "") for d in (job.get("departments") or []) if isinstance(d, dict)
    )

    return {
        "title":       (job.get("title") or "").strip(),
        "url":         job.get("absolute_url") or "",
        "company":     slug.replace("-", " ").title(),
        "location":    location,
        "description": (description or departments)[:5000],
    }


class GreenhouseScraper:
    """
    Greenhouse scraper.

    Usage:
        scraper = GreenhouseScraper()
        jobs = scraper.fetch_jobs(url, location_filter=["DACH"])
    """

    BASE_API = API_BASE

    def __init__(self, *, session: requests.Session | None = None,
                 timeout: int = 25):
        self.session = session or requests.Session()
        self.session.headers.update(HEADERS)
        self.timeout = timeout

    def fetch_jobs(
        self,
        url: str,
        *,
        location_filter: Iterable[str] | None = None,
        max_pages: int = 1,  # API returns the full board in one call
    ) -> list[dict]:
        slug, job_id = _extract_board_slug(url)
        if not slug:
            log.warning(f"[GreenhouseScraper] Could not extract board slug from {url}")
            return []

        if job_id:
            jobs = self._fetch_single(slug, job_id)
        else:
            jobs = self._fetch_board(slug)

        log.info(f"[GreenhouseScraper] {slug}: parsed {len(jobs)} job(s)")
        return filter_jobs(jobs, location_filter)

    def _fetch_board(self, slug: str) -> list[dict]:
        api_url = f"{self.BASE_API}/{slug}/jobs"
        try:
            resp = self.session.get(
                api_url, params={"content": "true"}, timeout=self.timeout,
            )
            log.info(f"[GreenhouseScraper] GET {resp.url} → HTTP {resp.status_code}")
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, json.JSONDecodeError) as e:
            log.error(f"[GreenhouseScraper] Board fetch failed for '{slug}': {e}")
            return []

        raw_jobs = data.get("jobs") or []
        return [_normalise_job(j, slug) for j in raw_jobs if j.get("title")]

    def _fetch_single(self, slug: str, job_id: str) -> list[dict]:
        api_url = f"{self.BASE_API}/{slug}/jobs/{job_id}"
        try:
            resp = self.session.get(api_url, timeout=self.timeout)
            log.info(f"[GreenhouseScraper] GET {resp.url} → HTTP {resp.status_code}")
            resp.raise_for_status()
            job = resp.json()
        except (requests.RequestException, json.JSONDecodeError) as e:
            log.error(f"[GreenhouseScraper] Single-job fetch failed: {e}")
            return []
        return [_normalise_job(job, slug)] if job.get("title") else []
