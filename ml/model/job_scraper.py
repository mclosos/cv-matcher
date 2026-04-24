"""
ml/model/job_scraper.py

Scrapes a single job listing page and returns structured data.
Works for: amazon.jobs, jobs.apple.com, linkedin.com/jobs, arbitrary pages.
"""

import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,*/*",
}


def scrape_job_url(url: str) -> dict:
    """
    Fetch a job listing URL and extract structured info.
    Returns:
      {title, description, company, location, url, raw_text}
    """
    domain = urlparse(url).netloc.lower()

    # ── Amazon Jobs detail page ───────────────────────────────────────────────
    if "amazon.jobs" in domain:
        return _scrape_amazon_detail(url)

    # ── Apple Jobs detail page ────────────────────────────────────────────────
    if "apple.com" in domain:
        return _scrape_apple_detail(url)

    # ── Generic HTML scraper (fallback) ───────────────────────────────────────
    return _scrape_generic(url)


# ── Amazon ────────────────────────────────────────────────────────────────────

def _scrape_amazon_detail(url: str) -> dict:
    """
    Amazon detail pages: /en/jobs/<id>
    Amazon also exposes job data as JSON in a <script> tag.
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except Exception as e:
        return _error_result(url, str(e))

    soup = BeautifulSoup(resp.text, "lxml")

    # Try JSON-LD first
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            import json
            data = json.loads(script.string)
            if isinstance(data, dict) and data.get("@type") == "JobPosting":
                desc = BeautifulSoup(data.get("description", ""), "lxml").get_text(" ")
                return {
                    "title":       data.get("title", ""),
                    "company":     data.get("hiringOrganization", {}).get("name", "Amazon"),
                    "location":    data.get("jobLocation", {}).get("address", {}).get("addressLocality", ""),
                    "description": desc,
                    "url":         url,
                    "raw_text":    desc,
                }
        except Exception:
            pass

    # Fallback: HTML extraction
    title = ""
    for sel in ["h1.job-title", "h1[data-test='job-title']", "h1"]:
        el = soup.select_one(sel)
        if el:
            title = el.get_text(strip=True)
            break

    desc_el = soup.select_one(".job-description, #job-description, .content")
    desc = desc_el.get_text(" ", strip=True) if desc_el else soup.get_text(" ", strip=True)[:5000]

    return {
        "title":       title,
        "company":     "Amazon",
        "location":    "",
        "description": desc[:5000],
        "url":         url,
        "raw_text":    desc[:5000],
    }


# ── Apple ─────────────────────────────────────────────────────────────────────

def _scrape_apple_detail(url: str) -> dict:
    """
    Apple detail pages expose data via their API:
    https://jobs.apple.com/api/role/detail/<positionId>
    """
    import json
    import re as _re

    # Extract positionId from URL: /en-us/details/200611169-2494/...
    id_match = _re.search(r"/details/(\d+)", url)
    if id_match:
        position_id = id_match.group(1)
        api_url = f"https://jobs.apple.com/api/role/detail/{position_id}"
        try:
            resp = requests.get(
                api_url,
                headers={**HEADERS,
                         "Accept": "application/json",
                         "Referer": "https://jobs.apple.com/"},
                timeout=20,
            )
            if resp.ok:
                data = resp.json()
                role = data.get("role") or data if isinstance(data, dict) else {}

                def to_str(v):
                    if not v: return ""
                    if isinstance(v, str): return v
                    if isinstance(v, list): return " ".join(to_str(i) for i in v)
                    if isinstance(v, dict): return " ".join(to_str(i) for i in v.values())
                    return str(v)

                title   = role.get("postingTitle") or role.get("title") or ""
                company = "Apple"
                loc_raw = role.get("locations") or role.get("location") or ""
                if isinstance(loc_raw, list):
                    location = ", ".join((l.get("name","") for l in loc_raw))
                else:
                    location = to_str(loc_raw)

                desc_parts = [
                    role.get("jobSummary",""),
                    role.get("keyQualifications",""),
                    role.get("description",""),
                    role.get("minimumQualifications",""),
                    role.get("preferredQualifications",""),
                ]
                desc = " ".join(to_str(p) for p in desc_parts if p)
                return {
                    "title": title, "company": company, "location": location,
                    "description": desc[:5000], "url": url, "raw_text": desc[:5000],
                }
        except Exception:
            pass

    return _scrape_generic(url)


# ── Generic fallback ──────────────────────────────────────────────────────────

def _scrape_generic(url: str) -> dict:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except Exception as e:
        return _error_result(url, str(e))

    soup = BeautifulSoup(resp.text, "lxml")

    # Remove nav/footer noise
    for tag in soup.select("nav, footer, header, script, style, [role=navigation]"):
        tag.decompose()

    # Title
    title = ""
    for sel in ["h1.job-title", "h1[class*=title]", "h1[class*=job]", "h1"]:
        el = soup.select_one(sel)
        if el:
            title = el.get_text(strip=True)
            break

    # OG tags as fallback
    if not title:
        og = soup.find("meta", property="og:title")
        if og:
            title = og.get("content", "")

    # Try JSON-LD
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            import json
            data = json.loads(script.string)
            if isinstance(data, dict) and data.get("@type") == "JobPosting":
                raw = BeautifulSoup(data.get("description",""), "lxml").get_text(" ")
                return {
                    "title":       data.get("title", title),
                    "company":     data.get("hiringOrganization",{}).get("name",""),
                    "location":    str(data.get("jobLocation",""))[:200],
                    "description": raw[:5000],
                    "url":         url,
                    "raw_text":    raw[:5000],
                }
        except Exception:
            pass

    # Main content extraction
    main = (soup.find("main") or
            soup.find(id=re.compile(r"(job|content|description)", re.I)) or
            soup.find(class_=re.compile(r"(job|posting|description|content)", re.I)) or
            soup.body)

    text = main.get_text(" ", strip=True) if main else soup.get_text(" ", strip=True)
    text = re.sub(r"\s{2,}", " ", text)

    return {
        "title":       title,
        "company":     "",
        "location":    "",
        "description": text[:5000],
        "url":         url,
        "raw_text":    text[:5000],
    }


def _error_result(url: str, error: str) -> dict:
    return {
        "title":       "",
        "company":     "",
        "location":    "",
        "description": "",
        "url":         url,
        "raw_text":    "",
        "error":       error,
    }
