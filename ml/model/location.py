"""
ml/model/location.py
══════════════════════════════════════════════════════════════════
Parse and match location from CV text and job listings.

Features:
  - Extract city + country from free text and structured fields
  - Normalize country names (Germany, Deutschland, DE → "germany")
  - Normalize city names (München, Munich → "munich")
  - Compute location match score:
      same city    → 1.0
      same country → 0.7
      remote       → 0.8  (always acceptable)
      no info      → 0.5  (neutral)
      different    → 0.2
"""

from __future__ import annotations
import re


# ── Country normalisations ─────────────────────────────────────────────────────

COUNTRY_ALIASES: dict[str, str] = {
    # Germany
    "germany": "germany", "deutschland": "germany", "allemagne": "germany",
    "de": "germany", "deu": "germany",
    # USA
    "united states": "usa", "united states of america": "usa",
    "us": "usa", "usa": "usa", "america": "usa",
    # UK
    "united kingdom": "uk", "great britain": "uk", "england": "uk",
    "gb": "uk", "gbr": "uk", "britain": "uk",
    # France
    "france": "france", "frankreich": "france", "fr": "france",
    # Netherlands
    "netherlands": "netherlands", "holland": "netherlands",
    "niederlande": "netherlands", "nl": "netherlands",
    # Austria
    "austria": "austria", "österreich": "austria", "at": "austria",
    # Switzerland
    "switzerland": "switzerland", "schweiz": "switzerland",
    "suisse": "switzerland", "ch": "switzerland",
    # Spain
    "spain": "spain", "españa": "spain", "es": "spain",
    # Poland
    "poland": "poland", "polen": "poland", "pl": "poland",
    # Czech Republic
    "czech republic": "czechia", "czechia": "czechia", "cz": "czechia",
    # Russia
    "russia": "russia", "russland": "russia", "ru": "russia",
    # Canada
    "canada": "canada", "ca": "canada",
    # Australia
    "australia": "australia", "au": "australia",
    # Remote
    "remote": "remote", "worldwide": "remote", "global": "remote",
    "anywhere": "remote",
}

# ── City normalisations ────────────────────────────────────────────────────────

CITY_ALIASES: dict[str, str] = {
    # Berlin
    "berlin": "berlin",
    # Munich
    "munich": "munich", "münchen": "munich", "muenchen": "munich",
    # Hamburg
    "hamburg": "hamburg",
    # Frankfurt
    "frankfurt": "frankfurt", "frankfurt am main": "frankfurt",
    # Cologne
    "cologne": "cologne", "köln": "cologne", "koeln": "cologne",
    # Stuttgart
    "stuttgart": "stuttgart",
    # Düsseldorf
    "düsseldorf": "dusseldorf", "duesseldorf": "dusseldorf", "dusseldorf": "dusseldorf",
    # London
    "london": "london",
    # Paris
    "paris": "paris",
    # Amsterdam
    "amsterdam": "amsterdam",
    # Vienna
    "vienna": "vienna", "wien": "vienna",
    # Zurich
    "zurich": "zurich", "zürich": "zurich", "zuerich": "zurich",
    # Warsaw
    "warsaw": "warsaw", "warszawa": "warsaw",
    # Prague
    "prague": "prague", "prag": "prague", "praha": "prague",
    # Moscow
    "moscow": "moscow", "moskau": "moscow", "moskva": "moscow",
    # New York
    "new york": "new_york", "nyc": "new_york", "new york city": "new_york",
    # San Francisco
    "san francisco": "san_francisco", "sf": "san_francisco",
    # Toronto
    "toronto": "toronto",
    # Sydney
    "sydney": "sydney",
}


# ── Known European tech hubs by country ───────────────────────────────────────

COUNTRY_CITIES: dict[str, list[str]] = {
    "germany":     ["berlin", "munich", "hamburg", "frankfurt", "cologne",
                    "stuttgart", "dusseldorf", "nuremberg", "leipzig"],
    "uk":          ["london", "manchester", "bristol", "edinburgh", "cambridge"],
    "france":      ["paris", "lyon", "toulouse", "bordeaux", "nantes"],
    "netherlands": ["amsterdam", "rotterdam", "the hague", "utrecht", "eindhoven"],
    "austria":     ["vienna", "graz", "linz", "salzburg"],
    "switzerland": ["zurich", "geneva", "bern", "basel"],
    "spain":       ["madrid", "barcelona", "valencia", "seville"],
    "poland":      ["warsaw", "krakow", "wroclaw", "gdansk"],
    "czechia":     ["prague", "brno"],
    "russia":      ["moscow", "saint petersburg", "novosibirsk"],
    "usa":         ["new_york", "san_francisco", "seattle", "austin",
                    "boston", "chicago", "los_angeles", "denver"],
}

# Reverse map: city → country
_CITY_TO_COUNTRY: dict[str, str] = {
    city: country
    for country, cities in COUNTRY_CITIES.items()
    for city in cities
}


# ── Parsing helpers ────────────────────────────────────────────────────────────

def _normalize_country(text: str) -> str | None:
    t = text.strip().lower()
    return COUNTRY_ALIASES.get(t)


def _normalize_city(text: str) -> str | None:
    t = text.strip().lower()
    return CITY_ALIASES.get(t)


def extract_location(text: str) -> dict:
    """
    Extract city and country from free text.
    Returns {"city": str|None, "country": str|None, "remote": bool}
    """
    text_lower = text.lower()

    # Remote check first
    if re.search(r"\b(remote|work from home|wfh|fully remote|100%\s*remote)\b",
                 text_lower):
        return {"city": None, "country": None, "remote": True}

    city    = None
    country = None

    # Try to extract known city names (longest match first)
    for alias in sorted(CITY_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", text_lower):
            city = CITY_ALIASES[alias]
            # Infer country from city if not found
            if city in _CITY_TO_COUNTRY:
                country = _CITY_TO_COUNTRY[city]
            break

    # Try to extract known country names
    for alias in sorted(COUNTRY_ALIASES.keys(), key=len, reverse=True):
        if alias in ("remote", "worldwide", "global", "anywhere"):
            continue
        if re.search(rf"\b{re.escape(alias)}\b", text_lower):
            found = COUNTRY_ALIASES[alias]
            if found != "remote":
                country = found
                break

    # If only country found and it has a capital, set it
    if country and not city:
        capital_map = {
            "germany": "berlin", "france": "paris",
            "uk": "london", "netherlands": "amsterdam",
            "austria": "vienna", "switzerland": "zurich",
            "spain": "madrid", "poland": "warsaw",
            "czechia": "prague",
        }
        # Don't infer city — only use what was explicitly found
        pass

    return {"city": city, "country": country, "remote": False}


def location_from_cv(cv_data: dict) -> dict:
    """
    Extract location from parsed CV data.
    Checks: contact line, summary, name line.
    """
    # Contact line often has "Germany, Berlin | ..."
    contact = cv_data.get("contact", "")
    summary = cv_data.get("summary", "")
    name    = cv_data.get("name", "")

    # Try contact first (most structured)
    for text in [contact, name, summary]:
        loc = extract_location(text)
        if loc["city"] or loc["country"] or loc["remote"]:
            return loc

    return {"city": None, "country": None, "remote": False}


def location_from_job(job: dict) -> dict:
    """
    Extract location from a job listing dict.
    Checks: location field, title, description.
    """
    # Job location field is most reliable
    loc_field = job.get("location", "")
    if loc_field:
        loc = extract_location(loc_field)
        if loc["city"] or loc["country"] or loc["remote"]:
            return loc

    # Fallback to description
    desc = job.get("description", "")[:500]
    loc = extract_location(desc)
    if loc["city"] or loc["country"] or loc["remote"]:
        return loc

    return {"city": None, "country": None, "remote": False}


# ── Match scoring ──────────────────────────────────────────────────────────────

def location_match_score(cv_loc: dict, job_loc: dict) -> tuple[float, str]:
    """
    Compute location compatibility score.
    Returns (score 0-1, match_label).
    """
    # Remote job — always acceptable
    if job_loc.get("remote"):
        return 0.85, "remote"

    # No location info anywhere — neutral
    if (not cv_loc.get("city") and not cv_loc.get("country") and
            not job_loc.get("city") and not job_loc.get("country")):
        return 0.5, "unknown"

    cv_city    = cv_loc.get("city")
    cv_country = cv_loc.get("country")
    job_city   = job_loc.get("city")
    job_country= job_loc.get("country")

    # Exact city match
    if cv_city and job_city and cv_city == job_city:
        return 1.0, "same_city"

    # Same country
    if cv_country and job_country and cv_country == job_country:
        return 0.7, "same_country"

    # CV city is in job's country
    if cv_city and job_country:
        if _CITY_TO_COUNTRY.get(cv_city) == job_country:
            return 0.7, "same_country"

    # Job city is in CV's country
    if job_city and cv_country:
        if _CITY_TO_COUNTRY.get(job_city) == cv_country:
            return 0.7, "same_country"

    # One side unknown
    if not job_country and not job_city:
        return 0.5, "job_no_location"
    if not cv_country and not cv_city:
        return 0.5, "cv_no_location"

    # Different country
    return 0.1, "different_country"


# ── Location-aware ranking ─────────────────────────────────────────────────────

def rerank_with_location(
    cv_data: dict,
    jobs: list[dict],
    min_same_country: int = 3,
) -> list[dict]:
    """
    Re-rank top-N jobs ensuring at least min_same_country results
    are from the same country as the CV.

    Algorithm:
      1. Parse CV location
      2. For each job parse location + compute location_score
      3. Blend location_score (15% weight) into existing score
      4. Among top-5: if < min_same_country from same country,
         swap in the best same-country job from the rest
      5. Within same-country group, city matches ranked first

    Attaches "location_info" dict to each job for UI display.
    """
    cv_loc = location_from_cv(cv_data)

    # Score each job
    for job in jobs:
        job_loc = location_from_job(job)
        loc_score, loc_label = location_match_score(cv_loc, job_loc)

        # Attach location metadata for UI
        job["location_info"] = {
            "parsed_city":    job_loc.get("city"),
            "parsed_country": job_loc.get("country"),
            "remote":         job_loc.get("remote", False),
            "match_label":    loc_label,
            "match_score":    round(loc_score, 2),
        }

        # Blend location into score (15% weight)
        base_score = job.get("score", 0) / 100  # normalise to 0-1
        blended    = base_score * 0.85 + loc_score * 0.15
        job["score_with_location"] = round(blended * 100, 1)

    # Sort by blended score
    jobs_sorted = sorted(jobs, key=lambda j: j.get("score_with_location", 0), reverse=True)

    # Guarantee location diversity in top-5 ─────────────────────────────────
    top5     = jobs_sorted[:5]
    rest     = jobs_sorted[5:]

    same_country_in_top = [
        j for j in top5
        if j["location_info"]["match_label"] in ("same_city", "same_country", "remote")
    ]

    if len(same_country_in_top) < min_same_country:
        # Find best same-country candidates from the rest
        need     = min_same_country - len(same_country_in_top)
        promoted = [
            j for j in rest
            if j["location_info"]["match_label"] in ("same_city", "same_country", "remote")
        ][:need]

        if promoted:
            # Remove the lowest-scoring non-same-country from top5
            evict_candidates = [
                j for j in top5
                if j["location_info"]["match_label"] not in ("same_city", "same_country", "remote")
            ]
            evict_candidates.sort(key=lambda j: j.get("score_with_location", 0))

            for promoted_job in promoted:
                if evict_candidates:
                    evicted = evict_candidates.pop(0)
                    top5 = [j for j in top5 if j is not evicted]
                    top5.append(promoted_job)

    # Final sort: city matches first, then country, then remote, then score
    def sort_key(j):
        lbl = j["location_info"]["match_label"]
        order = {"same_city": 0, "same_country": 1, "remote": 2,
                 "unknown": 3, "job_no_location": 3, "cv_no_location": 3,
                 "different_country": 4}
        return (order.get(lbl, 3), -j.get("score_with_location", 0))

    top5_sorted = sorted(top5, key=sort_key)

    # Replace score with blended score for display
    for job in top5_sorted:
        job["score"] = job.pop("score_with_location", job.get("score", 0))

    return top5_sorted
