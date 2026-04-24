"""
ml/model/experience.py
══════════════════════════════════════════════════════════════════
Experience years computation.

CV side:
  - Parse dates from experience entries
  - Find earliest relevant position (must partially match the target role)
  - Compute years from that date to today

Job side:
  - Scrape "X+ years", "X-Y years", "minimum X years" from requirements
  - Return required_min, required_max
  - Match: cv_years >= required_min
"""

from __future__ import annotations

import re
from datetime import datetime, date
from difflib import SequenceMatcher


# ── Date parsing ──────────────────────────────────────────────────────────────

_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    "january": 1, "february": 2, "march": 3, "april": 4,
    "june": 6, "july": 7, "august": 8, "september": 9,
    "october": 10, "november": 11, "december": 12,
}

def _parse_date(s: str) -> date | None:
    """
    Parse various date formats from experience lines.
    Handles: "09.2022", "2022", "Jan 2022", "January 2022", "Present", "Current"
    """
    s = s.strip().lower()

    if s in ("present", "current", "now", "heute", "aktuell"):
        return date.today()

    # MM.YYYY
    m = re.match(r"(\d{1,2})\.(\d{4})", s)
    if m:
        return date(int(m.group(2)), int(m.group(1)), 1)

    # YYYY
    m = re.match(r"^(\d{4})$", s)
    if m:
        return date(int(m.group(1)), 1, 1)

    # Month YYYY or YYYY Month
    for month_name, month_num in _MONTH_MAP.items():
        pattern = rf"(?:{month_name})\s*(\d{{4}})|(\d{{4}})\s*(?:{month_name})"
        m = re.search(pattern, s)
        if m:
            year = int(m.group(1) or m.group(2))
            return date(year, month_num, 1)

    # YYYY-MM or YYYY/MM
    m = re.match(r"(\d{4})[-/](\d{1,2})", s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), 1)

    return None


def _years_between(start: date, end: date | None = None) -> float:
    """Compute fractional years between two dates."""
    if end is None:
        end = date.today()
    delta = end - start
    return round(delta.days / 365.25, 1)


# ── Role relevance ────────────────────────────────────────────────────────────

_ROLE_KEYWORDS = {
    # Test / QA
    "test", "testing", "qa", "qe", "sdet", "automation", "quality",
    # Dev
    "engineer", "developer", "dev", "software", "backend", "frontend",
    "fullstack", "platform", "infrastructure", "devops", "sre", "cloud",
    # Data / ML
    "data", "ml", "ai", "machine learning", "deep learning", "scientist",
    # Management
    "lead", "manager", "head", "director", "architect",
}

def _role_similarity(title_a: str, title_b: str) -> float:
    """
    Compute how relevant one job title is to another.
    Uses word overlap on role keywords + fuzzy string match.
    """
    a, b = title_a.lower(), title_b.lower()
    tokens_a = set(re.findall(r"\w+", a))
    tokens_b = set(re.findall(r"\w+", b))

    kw_a = tokens_a & _ROLE_KEYWORDS
    kw_b = tokens_b & _ROLE_KEYWORDS

    # Keyword overlap
    if kw_a or kw_b:
        kw_sim = len(kw_a & kw_b) / max(len(kw_a | kw_b), 1)
    else:
        kw_sim = 0.0

    # Fuzzy title match
    fuzzy = SequenceMatcher(None, a, b).ratio()

    return max(kw_sim, fuzzy * 0.7)


# ── CV experience years ───────────────────────────────────────────────────────

_DATE_PATTERN = re.compile(
    r"""
    (?:
        \b(\d{1,2})\.(\d{4})\b         # MM.YYYY
      | \b(\d{4})\b                    # YYYY
      | \b(jan|feb|mar|apr|may|jun|
             jul|aug|sep|oct|nov|dec
             |january|february|march|april|
             june|july|august|september|
             october|november|december)\s+(\d{4})\b
    )
    \s*[-–—~to]+\s*
    (?:
        \b(\d{1,2})\.(\d{4})\b
      | \b(\d{4})\b
      | \b(present|current|now|heute|aktuell)\b
      | \b(jan|feb|mar|apr|may|jun|
             jul|aug|sep|oct|nov|dec
             |january|february|march|april|
             june|july|august|september|
             october|november|december)\s+(\d{4})\b
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)


def parse_period(period_str: str) -> tuple[date | None, date | None]:
    """Parse a period string like '09.2022-PRESENT' → (start_date, end_date)."""
    if not period_str:
        return None, None

    # Split on separator
    parts = re.split(r"\s*[-–—~to]+\s*", period_str.strip(), maxsplit=1)
    if len(parts) != 2:
        return None, None

    start = _parse_date(parts[0])
    end   = _parse_date(parts[1])
    return start, end


def cv_years_of_experience(
    experience: list[dict],
    target_title: str = "",
    min_relevance: float = 0.2,
) -> dict:
    """
    Compute years of experience from CV experience entries.

    Args:
        experience: list of {title, period, description} from cv_parser
        target_title: the role we're matching against (e.g. "Senior SDET")
        min_relevance: minimum role similarity to count a position

    Returns:
        {
          total_years: float,        # all positions combined
          relevant_years: float,     # only positions relevant to target
          earliest_relevant: date | None,
          positions: list of parsed positions,
        }
    """
    today = date.today()
    parsed_positions = []

    for job in experience:
        title  = job.get("title", "")
        period = job.get("period", "")

        start, end = parse_period(period)
        if start is None:
            continue

        if end is None:
            end = today

        years = _years_between(start, end)
        relevance = _role_similarity(title, target_title) if target_title else 0.5

        parsed_positions.append({
            "title":     title,
            "start":     start,
            "end":       end,
            "years":     years,
            "relevance": round(relevance, 2),
        })

    # Total years (latest end - earliest start, accounting for gaps)
    total_years = 0.0
    relevant_positions = []
    earliest_relevant = None

    for pos in parsed_positions:
        total_years += pos["years"]
        if pos["relevance"] >= min_relevance:
            relevant_positions.append(pos)
            if earliest_relevant is None or pos["start"] < earliest_relevant:
                earliest_relevant = pos["start"]

    # Relevant years = from earliest relevant position to today
    relevant_years = _years_between(earliest_relevant) if earliest_relevant else 0.0

    return {
        "total_years":       round(total_years, 1),
        "relevant_years":    round(relevant_years, 1),
        "earliest_relevant": earliest_relevant,
        "n_positions":       len(parsed_positions),
        "n_relevant":        len(relevant_positions),
        "positions":         parsed_positions,
    }


# ── Job requirements years ────────────────────────────────────────────────────

_YRS_PATTERNS = [
    # "10+ years", "5+ years of experience"
    (r"(\d+)\+\s*(?:years?|yrs?)(?:\s+of)?(?:\s+experience)?", "min_plus"),
    # "3-5 years", "3 to 5 years"
    (r"(\d+)\s*[-–to]+\s*(\d+)\s*(?:years?|yrs?)(?:\s+of)?(?:\s+experience)?", "range"),
    # "minimum 3 years", "at least 5 years"
    (r"(?:minimum|at\s+least|min\.?)\s+(\d+)\s*(?:years?|yrs?)", "minimum"),
    # "3 years of experience"
    (r"(\d+)\s+(?:years?|yrs?)\s+of\s+(?:relevant\s+)?experience", "exact"),
    # "experience of 5 years"
    (r"experience\s+of\s+(\d+)\s*(?:years?|yrs?)", "exact"),
    # "5 year experience"
    (r"(\d+)\s+year\s+experience", "exact"),
]


def job_required_years(job_text: str) -> dict:
    """
    Extract required years of experience from job description.

    Returns:
        {
          required_min: int,    # minimum years required (0 if not stated)
          required_max: int,    # maximum (0 if open-ended)
          stated: bool,         # was it explicitly stated
          raw_matches: list[str],
        }
    """
    text_lower = job_text.lower()
    results = []

    for pattern, kind in _YRS_PATTERNS:
        for m in re.finditer(pattern, text_lower):
            if kind == "range":
                lo, hi = int(m.group(1)), int(m.group(2))
                results.append((lo, hi))
            elif kind == "min_plus":
                lo = int(m.group(1))
                results.append((lo, 0))
            else:  # exact, minimum
                lo = int(m.group(1))
                results.append((lo, lo))

    if not results:
        return {"required_min": 0, "required_max": 0, "stated": False, "raw_matches": []}

    # Take the most lenient (lowest) min requirement
    min_req = min(r[0] for r in results)
    max_req = max(r[1] for r in results)

    return {
        "required_min": min_req,
        "required_max": max_req,
        "stated":       True,
        "raw_matches":  results,
    }


def experience_match_score(
    cv_experience: list[dict],
    job_text: str,
    target_title: str = "",
) -> dict:
    """
    Compute experience match score between CV and job.

    Returns:
        {
          score: float (0-1),
          cv_years: float,
          required_min: int,
          required_max: int,
          match_label: str,  # "overqualified" | "match" | "underqualified" | "unknown"
        }
    """
    cv_exp   = cv_years_of_experience(cv_experience, target_title)
    job_reqs = job_required_years(job_text)

    cv_yrs  = cv_exp["relevant_years"] or cv_exp["total_years"]
    req_min = job_reqs["required_min"]
    req_max = job_reqs["required_max"]

    if not job_reqs["stated"] or req_min == 0:
        # No stated requirement — neutral
        return {
            "score":        0.75,
            "cv_years":     cv_yrs,
            "required_min": 0,
            "required_max": 0,
            "match_label":  "unknown",
        }

    # Score calculation
    if cv_yrs >= req_min:
        if req_max > 0 and cv_yrs > req_max * 2:
            score = 0.7   # overqualified
            label = "overqualified"
        else:
            score = 1.0   # match
            label = "match"
    elif cv_yrs >= req_min * 0.75:
        score = 0.6       # slightly under
        label = "slight_gap"
    elif cv_yrs >= req_min * 0.5:
        score = 0.3
        label = "underqualified"
    else:
        score = 0.1
        label = "significantly_underqualified"

    return {
        "score":        score,
        "cv_years":     cv_yrs,
        "required_min": req_min,
        "required_max": req_max,
        "match_label":  label,
    }


# ── Location extraction ───────────────────────────────────────────────────────

# Known country names + ISO codes
_COUNTRIES = {
    "germany": "germany", "deutschland": "germany", "de": "germany",
    "united states": "usa", "usa": "usa", "us": "usa", "america": "usa",
    "united kingdom": "uk", "uk": "uk", "gb": "uk", "britain": "uk", "england": "uk",
    "france": "france", "fr": "france",
    "netherlands": "netherlands", "nl": "netherlands", "holland": "netherlands",
    "austria": "austria", "at": "austria", "österreich": "austria",
    "switzerland": "switzerland", "ch": "switzerland",
    "spain": "spain", "es": "spain", "españa": "spain",
    "italy": "italy", "it": "italy", "italia": "italy",
    "poland": "poland", "pl": "poland",
    "russia": "russia", "ru": "russia",
    "canada": "canada", "ca": "canada",
    "australia": "australia", "au": "australia",
    "ireland": "ireland", "ie": "ireland",
    "sweden": "sweden", "se": "sweden",
    "norway": "norway", "no": "norway",
    "denmark": "denmark", "dk": "denmark",
    "finland": "finland", "fi": "finland",
    "portugal": "portugal", "pt": "portugal",
    "czech republic": "czech", "czechia": "czech", "cz": "czech",
    "romania": "romania", "ro": "romania",
    "ukraine": "ukraine", "ua": "ukraine",
    "remote": "remote",
}

# Major cities → canonical name
_CITIES = {
    "berlin": "berlin", "münchen": "munich", "munich": "munich",
    "hamburg": "hamburg", "frankfurt": "frankfurt", "cologne": "cologne",
    "köln": "cologne", "stuttgart": "stuttgart", "düsseldorf": "dusseldorf",
    "dusseldorf": "dusseldorf", "nuremberg": "nuremberg", "nürnberg": "nuremberg",
    "london": "london", "manchester": "manchester", "edinburgh": "edinburgh",
    "paris": "paris", "amsterdam": "amsterdam", "rotterdam": "rotterdam",
    "vienna": "vienna", "wien": "vienna", "zurich": "zurich", "zürich": "zurich",
    "madrid": "madrid", "barcelona": "barcelona",
    "milan": "milan", "milano": "milan", "rome": "rome", "roma": "rome",
    "new york": "new_york", "san francisco": "san_francisco", "seattle": "seattle",
    "austin": "austin", "boston": "boston", "chicago": "chicago",
    "toronto": "toronto", "vancouver": "vancouver",
    "moscow": "moscow", "москва": "moscow",
    "warsaw": "warsaw", "warszawa": "warsaw",
    "prague": "prague", "praha": "prague",
    "stockholm": "stockholm", "oslo": "oslo", "copenhagen": "copenhagen",
    "helsinki": "helsinki", "dublin": "dublin", "lisbon": "lisbon", "lisboa": "lisbon",
    "bucharest": "bucharest", "budapest": "budapest",
}


def parse_location(text: str) -> dict:
    """
    Extract country and city from any text (CV contact line, job location field).

    Returns: {country: str|None, city: str|None, remote: bool}
    """
    t = text.lower().strip()

    remote = "remote" in t or "hybrid" in t or "home office" in t or "homeoffice" in t

    country = None
    city    = None

    # Check cities first (more specific)
    for name, canonical in sorted(_CITIES.items(), key=lambda x: -len(x[0])):
        if name in t:
            city = canonical
            break

    # Check countries
    for name, canonical in sorted(_COUNTRIES.items(), key=lambda x: -len(x[0])):
        if name in t:
            country = canonical
            break

    # Heuristic: "City, Country" or "City, DE" patterns
    m = re.search(r"([a-zA-ZäöüÄÖÜß\s]+),\s*([a-zA-Z]{2,})", text)
    if m and not city:
        maybe_city = m.group(1).strip().lower()
        if maybe_city in _CITIES:
            city = _CITIES[maybe_city]
    if m and not country:
        maybe_country = m.group(2).strip().lower()
        if maybe_country in _COUNTRIES:
            country = _COUNTRIES[maybe_country]

    return {"country": country, "city": city, "remote": remote}


def location_match_score(cv_location: dict, job_location: dict) -> float:
    """
    Score location compatibility between CV and job.

    Returns 0.0–1.0:
      1.0 — same city
      0.8 — same country
      0.6 — one is remote
      0.3 — different country (might be OK for remote-friendly)
      0.1 — clear mismatch
    """
    if not cv_location or not job_location:
        return 0.7   # no info — neutral

    cv_remote  = cv_location.get("remote", False)
    job_remote = job_location.get("remote", False)
    cv_country = cv_location.get("country")
    job_country= job_location.get("country")
    cv_city    = cv_location.get("city")
    job_city   = job_location.get("city")

    # Remote overrides everything
    if job_remote or cv_remote:
        return 0.75

    # Same city → best match
    if cv_city and job_city and cv_city == job_city:
        return 1.0

    # Same country
    if cv_country and job_country and cv_country == job_country:
        return 0.8

    # No country info
    if not cv_country or not job_country:
        return 0.65

    # Different countries
    return 0.2
