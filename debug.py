#!/usr/bin/env python3
"""
CV Matcher — Universal Debugger

Usage:
  python debug.py <url>
  python debug.py https://www.amazon.jobs/de/search?base_query=SDET
  python debug.py https://jobs.apple.com/en-us/search?location=germany-DEU
  python debug.py https://example.com  # unsupported site test
"""

import sys
import json
import time

sys.path.insert(0, __import__("os").path.dirname(__file__))

from scrapers.registry import detect_site, SUPPORTED_SITES

SEP  = "─" * 60
SEP2 = "═" * 60


def header(title):
    print(f"\n{SEP2}")
    print(f"  {title}")
    print(SEP2)


def section(title):
    print(f"\n{SEP}")
    print(f"  {title}")
    print(SEP)


def check_url(url: str):
    header(f"CV Matcher Debug  ·  {url}")

    # ── 1. Basic URL validation ──────────────────────────────────
    section("1 · URL Validation")
    from urllib.parse import urlparse, parse_qs
    try:
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError("Missing scheme or domain")
        print(f"  ✓ Valid URL")
        print(f"  Scheme:  {parsed.scheme}")
        print(f"  Domain:  {parsed.netloc}")
        print(f"  Path:    {parsed.path}")
        qs = parse_qs(parsed.query)
        if qs:
            print(f"  Params:")
            for k, v in qs.items():
                print(f"    {k} = {v[0]}")
    except Exception as e:
        print(f"  ✕ Invalid URL: {e}")
        return

    # ── 2. Site support check ────────────────────────────────────
    section("2 · Site Support Check")
    site = detect_site(url)
    if site:
        print(f"  ✓ SUPPORTED: {site['name']}  (pattern: '{site['pattern']}')")
    else:
        print(f"  ✕ NOT SUPPORTED")
        print(f"\n  Supported sites:")
        for s in SUPPORTED_SITES:
            print(f"    • {s['name']}  →  {s['pattern']}")
        print("\n  Nothing more to check.")
        return

    # ── 3. Scraper init ──────────────────────────────────────────
    section("3 · Scraper Init & Param Parsing")
    from scrapers.registry import get_scraper
    scraper = get_scraper(url)
    print(f"  Scraper class: {scraper.__class__.__name__}")

    # Show parsed params depending on scraper type
    if "amazon" in site["pattern"]:
        from scrapers.amazon_jobs import _parse_url, BASE_SEARCH_URL, HEADERS
        params = _parse_url(url)
        params_display = {**params, "offset": 0, "result_limit": 5}
        print(f"  API endpoint: {BASE_SEARCH_URL}")
        print(f"  Parsed params:")
        for k, v in params_display.items():
            if v:
                print(f"    {k} = {v}")

    elif "apple" in site["pattern"]:
        from scrapers.apple_jobs import _parse_url, _build_payload, SEARCH_API
        params = _parse_url(url)
        payload = _build_payload(params, page=1, page_size=5)
        print(f"  API endpoint (POST): {SEARCH_API}")
        print(f"  Parsed params:")
        for k, v in params.items():
            print(f"    {k} = {v!r}")
        print(f"  POST payload: {json.dumps(payload, indent=4)}")

    # ── 4. Live API test (1 page, 5 results) ─────────────────────
    section("4 · Live API Test  (fetching first 5 jobs…)")
    import requests as req

    try:
        if "amazon" in site["pattern"]:
            from scrapers.amazon_jobs import _parse_url, BASE_SEARCH_URL, HEADERS
            p = _parse_url(url)
            p["offset"] = 0
            p["result_limit"] = 5
            t0 = time.time()
            resp = req.get(BASE_SEARCH_URL, params=p, headers=HEADERS, timeout=20)

        elif "apple" in site["pattern"]:
            from scrapers.apple_jobs import _parse_url, _build_payload, SEARCH_API, HEADERS
            p = _parse_url(url)
            payload = _build_payload(p, page=1, page_size=5)
            t0 = time.time()
            resp = req.post(SEARCH_API, json=payload, headers=HEADERS, timeout=20)

        elapsed = time.time() - t0
        print(f"  HTTP {resp.status_code}  ({elapsed:.2f}s)")
        print(f"  Final URL: {resp.url}")
        print(f"  Response size: {len(resp.text)} bytes")

        if resp.status_code == 403:
            print("  ✕ 403 Forbidden — site is blocking the request")
            print("    Try: copy the cURL from browser DevTools > Network tab")
            return

        if not resp.ok:
            print(f"  ✕ HTTP error. Body preview:\n{resp.text[:500]}")
            return

        try:
            data = resp.json()
        except Exception:
            print(f"  ✕ Response is not JSON. Preview:\n{resp.text[:500]}")
            return

        print(f"  Response keys: {list(data.keys())}")

        # Find the jobs list
        jobs_list = (
            data.get("jobs") or data.get("searchResults") or
            data.get("roles") or data.get("results") or []
        )
        total = data.get("hits", data.get("totalRecords", data.get("total", "?")))
        print(f"  Jobs in response: {len(jobs_list)}  (total available: {total})")

        if not jobs_list:
            print(f"\n  ✕ No jobs returned. Full response:\n{json.dumps(data, indent=2)[:1500]}")
            return

        print(f"\n  First job field names: {list(jobs_list[0].keys())}\n")
        print("  Top jobs found:")
        for i, job in enumerate(jobs_list[:5], 1):
            title = (job.get("title") or job.get("postingTitle") or
                     job.get("name") or job.get("jobTitle") or "?")
            loc   = (job.get("location") or job.get("city") or
                     job.get("normalizedLocation") or "?")
            jid   = (job.get("id_icims") or job.get("positionId") or
                     job.get("jobId") or "?")
            print(f"    {i}. [{jid}] {title}  |  {loc}")

    except req.RequestException as e:
        print(f"  ✕ Request failed: {e}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python debug.py <url>")
        print("Example: python debug.py 'https://www.amazon.jobs/de/search?base_query=SDET'")
        sys.exit(1)

    check_url(sys.argv[1])
    print(f"\n{'═'*60}\n")
