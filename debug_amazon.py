#!/usr/bin/env python3
"""
Run this script to debug the Amazon Jobs API directly.

Usage:
  python debug_amazon.py
  python debug_amazon.py "https://www.amazon.jobs/de/search?base_query=SDET"
"""
import sys
import json
import requests
from urllib.parse import urlparse, parse_qs

BASE_SEARCH_URL = "https://www.amazon.jobs/en/search.json"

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

url = sys.argv[1] if len(sys.argv) > 1 else \
    "https://www.amazon.jobs/de/search?base_query=SDET&loc_query=&latitude=&longitude=&loc_group_id=&invalid_location=false"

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
    "sort":             first("sort", "relevant"),
    "offset":           0,
    "result_limit":     10,
}

print(f"\n{'='*60}")
print(f"Testing Amazon Jobs API")
print(f"Input URL: {url}")
print(f"API URL:   {BASE_SEARCH_URL}")
print(f"Params:    {json.dumps(params, indent=2)}")
print(f"{'='*60}\n")

try:
    resp = requests.get(BASE_SEARCH_URL, params=params, headers=HEADERS, timeout=20)
    print(f"Status: {resp.status_code}")
    print(f"Final URL: {resp.url}")
    print(f"Response size: {len(resp.text)} chars\n")

    if resp.status_code == 403:
        print("❌ 403 Forbidden — Amazon is blocking.")
        print("   Try: copy request from browser DevTools → Network tab")
        print("   Look for: /en/search.json call, copy as cURL")
        sys.exit(1)

    try:
        data = resp.json()
        print(f"Response keys: {list(data.keys())}")
        jobs = data.get("jobs", data.get("jobResults", []))
        print(f"Jobs found: {len(jobs)} (total hits: {data.get('hits', '?')})\n")

        for i, job in enumerate(jobs[:5]):
            print(f"--- Job {i+1} ---")
            print(f"  Keys available: {list(job.keys())}")
            print(f"  Title:    {job.get('title', job.get('jobTitle', 'N/A'))}")
            print(f"  ID:       {job.get('id_icims', job.get('jobId', 'N/A'))}")
            print(f"  Location: {job.get('location', job.get('city', 'N/A'))}")
            print(f"  Category: {job.get('job_category', 'N/A')}")
            print()

    except json.JSONDecodeError:
        print("❌ Response is not JSON!")
        print(f"Raw (first 1000 chars):\n{resp.text[:1000]}")

except requests.RequestException as e:
    print(f"❌ Request failed: {e}")
