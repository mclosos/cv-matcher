"""
scrapers/_filter.py
══════════════════════════════════════════════════════════════════
Shared helpers for filtering scraped jobs by location (country / region).

Used by every scraper that accepts a `location_filter=[...]` argument.
"""

from __future__ import annotations
import re
from typing import Iterable

from scrapers.regions import (
    COUNTRY_ALIASES,
    expand_filter,
    normalize_country,
)


# Match aliases (with length ≥2) using word boundaries to avoid spurious hits.
_ALIAS_KEYS = sorted(
    (k for k in COUNTRY_ALIASES if len(k) >= 2),
    key=len, reverse=True,
)
_ALIAS_RE = re.compile(
    r"(?<![a-z])(" + "|".join(re.escape(k) for k in _ALIAS_KEYS) + r")(?![a-z])",
    re.IGNORECASE,
)

REMOTE_RE = re.compile(
    r"\b(remote|work\s*from\s*home|wfh|fully\s*remote|100\s*%\s*remote|anywhere)\b",
    re.IGNORECASE,
)


def extract_countries(text: str) -> set[str]:
    """Return alpha-2 country codes mentioned in *text*."""
    if not text:
        return set()
    out: set[str] = set()
    for m in _ALIAS_RE.finditer(text):
        code = COUNTRY_ALIASES.get(m.group(1).lower())
        if code:
            out.add(code)
    return out


def is_remote(text: str) -> bool:
    return bool(text and REMOTE_RE.search(text))


def job_country_codes(job: dict) -> set[str]:
    """
    Inspect a job dict and return the alpha-2 country codes we can derive.
    Tries (in order):  structured `country` field, `location` field,
    first ~600 chars of `description`.
    """
    out: set[str] = set()

    raw_country = (job.get("country") or "").strip()
    if raw_country:
        c = normalize_country(raw_country)
        if c:
            out.add(c)

    out |= extract_countries(job.get("location", ""))

    if not out:
        out |= extract_countries((job.get("description") or "")[:600])

    return out


def filter_jobs(
    jobs: list[dict],
    location_filter: Iterable[str] | None,
) -> list[dict]:
    """
    Return only jobs whose location matches the filter.

    `location_filter` is None or empty → returns input as-is.
    Special tokens: "remote"/"anywhere"/"wfh" accept remote jobs;
                    "any"/"*"/"unknown"   accept jobs we couldn't geo-parse.
    """
    if not location_filter:
        return jobs

    raw_values = [v.strip() for v in location_filter if v and v.strip()]
    if not raw_values:
        return jobs

    keys_lower      = {v.lower() for v in raw_values}
    accept_remote   = bool({"remote", "anywhere", "wfh"} & keys_lower)
    accept_unknown  = bool({"any", "*", "unknown"} & keys_lower)
    allowed         = expand_filter(raw_values)

    if not allowed and not accept_remote and not accept_unknown:
        # Filter resolved to nothing meaningful — keep all jobs (be safe).
        return jobs

    kept: list[dict] = []
    for job in jobs:
        loc_text = " ".join(str(job.get(k, "")) for k in ("location", "country"))
        if accept_remote and is_remote(
            loc_text + " " + (job.get("description") or "")[:300]
        ):
            kept.append(job)
            continue

        codes = job_country_codes(job)
        if codes & allowed:
            kept.append(job)
            continue

        if not codes and accept_unknown:
            kept.append(job)

    return kept
