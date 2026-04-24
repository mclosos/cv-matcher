"""
backend/matcher.py
══════════════════════════════════════════════════════════════════
Job ranking engine — ML hybrid scorer + geo filtering.

Geo policy for top-5:
  - Parse location from each job (city, country, remote)
  - At least 3 of top-5 must match CV country (or be remote)
  - City match gets +15% score bonus
  - Country match gets +5% bonus
  - Different country gets -20% penalty (can still appear if very strong match)
"""

import re
import logging
from difflib import SequenceMatcher

log = logging.getLogger(__name__)


# ── ML scorer ────────────────────────────────────────────────────────────────

def _ml_score(cv_data: dict, job: dict) -> dict | None:
    try:
        from ml.model.scorer import score_pair
        from ml.model.keyword_extractor import matched_keywords_smart, missing_keywords_smart
        from ml.model.experience import experience_match_score

        result  = score_pair(cv_data, job, mode="hybrid")
        matched = matched_keywords_smart(cv_data, job)
        missing = missing_keywords_smart(cv_data, job, top_n=15)

        exp_match = experience_match_score(
            cv_data.get("experience", []),
            f"{job.get('title','')} {job.get('description','')}",
            target_title=cv_data.get("title", ""),
        )

        ml_score  = result["prediction"]["score"]
        exp_score = exp_match["score"]
        blended   = ml_score * 0.90 + exp_score * 0.10

        breakdown = _flatten_groups(result.get("feature_groups", {}))
        breakdown["Experience"] = round(exp_score * 100, 1)

        return {
            "score":            round(blended * 100, 1),
            "confidence":       round(result["prediction"]["confidence"] * 100, 1),
            "source":           result["prediction"]["source"],
            "score_breakdown":  breakdown,
            "matched_keywords": [k["word"] if isinstance(k, dict) else k for k in matched[:12]],
            "missing_keywords": [k["word"] if isinstance(k, dict) else k for k in missing[:10]],
            "raw_features":     result.get("raw_features", []),
            "mode":             "ml_hybrid",
            "experience": {
                "cv_years":     exp_match["cv_years"],
                "required_min": exp_match["required_min"],
                "required_max": exp_match["required_max"],
                "match_label":  exp_match["match_label"],
            },
        }
    except Exception as e:
        log.warning(f"ML scorer failed, falling back to heuristic: {e}")
        return None


def _flatten_groups(feature_groups: dict) -> dict:
    flat = {}
    for group_name, feats in feature_groups.items():
        if isinstance(feats, dict):
            vals = [v for v in feats.values() if isinstance(v, (int, float))]
            if vals:
                flat[group_name] = round(sum(vals) / len(vals) * 100, 1)
    return flat


# ── Heuristic fallback ────────────────────────────────────────────────────────

_SENIORITY = {
    "intern": 0, "junior": 1, "mid": 2, "middle": 2, "medior": 2,
    "senior": 3, "sr": 3, "lead": 4, "staff": 4, "principal": 5,
    "head": 6, "director": 7,
}

def _title_similarity(cv_title: str, job_title: str) -> float:
    cv, jt = cv_title.lower(), job_title.lower()
    base = SequenceMatcher(None, cv, jt).ratio()
    role_words = {"engineer","developer","qa","sdet","test","automation",
                  "backend","frontend","fullstack","devops","data","ml","senior","lead"}
    cv_tok = set(re.findall(r"\w+", cv))
    jt_tok = set(re.findall(r"\w+", jt))
    bonus = len((cv_tok & jt_tok) & role_words) * 0.08
    return min(1.0, base + bonus)

def _buzzword_score(cv_buzzwords: list, job_text: str) -> float:
    if not cv_buzzwords: return 0.0
    jl = job_text.lower()
    return min(1.0, sum(1 for bw in cv_buzzwords if bw in jl) / len(cv_buzzwords))

def _seniority_score(cv_title: str, job_title: str) -> float:
    def level(text):
        tl = text.lower()
        for k in sorted(_SENIORITY, key=len, reverse=True):
            if k in tl: return _SENIORITY[k]
        return 2
    diff = abs(level(cv_title) - level(job_title))
    return [1.0, 0.6, 0.2, 0.0][min(diff, 3)]

def _heuristic_score(cv_data: dict, job: dict) -> dict:
    cv_title     = cv_data.get("title", "")
    cv_buzzwords = cv_data.get("buzzwords", [])
    job_title    = job.get("title", "")
    job_text     = f"{job_title} {job.get('description', '')}".lower()

    t = _title_similarity(cv_title, job_title)
    b = _buzzword_score(cv_buzzwords, job_text)
    s = _seniority_score(cv_title, job_title)
    total = t * 0.40 + b * 0.45 + s * 0.15
    matched = [bw for bw in cv_buzzwords if bw in job_text][:12]

    return {
        "score":           round(total * 100, 1),
        "confidence":      0,
        "source":          "heuristic",
        "score_breakdown": {"Title": round(t*100,1), "Keywords": round(b*100,1), "Seniority": round(s*100,1)},
        "matched_keywords":matched,
        "missing_keywords":[],
        "raw_features":    [],
        "mode":            "heuristic",
        "experience":      {"cv_years": 0, "required_min": 0, "required_max": 0, "match_label": "unknown"},
    }


# ── Geo scoring ───────────────────────────────────────────────────────────────

def _parse_job_location(job: dict) -> dict:
    """Extract location from job dict."""
    from ml.model.experience import parse_location
    location_str = job.get("location", "")
    desc_str     = job.get("description", "")[:500]
    return parse_location(f"{location_str} {desc_str}")


def _apply_geo_bonus(score: float, cv_loc: dict, job_loc: dict) -> tuple[float, dict]:
    """
    Apply geo bonus/penalty to raw score.
    Returns (adjusted_score, geo_info).
    """
    from ml.model.experience import location_match_score
    geo_score = location_match_score(cv_loc, job_loc)

    geo_info = {
        "job_country": job_loc.get("country"),
        "job_city":    job_loc.get("city"),
        "remote":      job_loc.get("remote", False),
        "cv_country":  cv_loc.get("country"),
        "cv_city":     cv_loc.get("city"),
        "geo_match":   "city" if (job_loc.get("city") and job_loc.get("city") == cv_loc.get("city"))
                       else "country" if (job_loc.get("country") and job_loc.get("country") == cv_loc.get("country"))
                       else "remote" if job_loc.get("remote")
                       else "mismatch",
    }

    # City match: +15%, Country match: +5%, Remote: +0%, Mismatch: -20%
    multiplier = {"city": 1.15, "country": 1.05, "remote": 1.0, "mismatch": 0.80}
    adjusted = min(100.0, score * multiplier.get(geo_info["geo_match"], 1.0))

    return round(adjusted, 1), geo_info


def _geo_filter_top5(scored_jobs: list[dict], cv_loc: dict) -> list[dict]:
    """
    Select top-5 from ranked list ensuring geo diversity policy:
    - At least 3 must match CV country OR be remote
    - City matches get priority
    - If < 3 country-matches exist, fill with best available
    """
    cv_country = cv_loc.get("country") if cv_loc else None

    def is_country_match(job):
        geo = job.get("_geo", {})
        return (geo.get("remote") or
                geo.get("job_country") == cv_country or
                not cv_country or not geo.get("job_country"))

    country_matches = [j for j in scored_jobs if is_country_match(j)]
    other           = [j for j in scored_jobs if not is_country_match(j)]

    result = []

    # Take up to 5 from country matches first (already sorted by score)
    result.extend(country_matches[:5])

    # If fewer than 3 country matches, we still show what we have
    # Fill remaining slots with best available from other countries
    if len(result) < 5:
        for job in other:
            if len(result) >= 5:
                break
            result.append(job)

    # Re-sort by adjusted score
    result.sort(key=lambda x: x["score"], reverse=True)

    # Ensure at least 3 country-match positions (swap in if needed)
    # Count how many of the current top-5 are country matches
    top5 = result[:5]
    n_country = sum(1 for j in top5 if is_country_match(j))

    if n_country < 3 and len(country_matches) >= 3:
        # Replace the lowest-scoring non-matches with country matches
        non_matches_in_top5 = [j for j in top5 if not is_country_match(j)]
        available_country = [j for j in country_matches if j not in top5]

        for i, non_match in enumerate(sorted(non_matches_in_top5, key=lambda x: x["score"])):
            if i >= len(available_country): break
            top5.remove(non_match)
            top5.append(available_country[i])
            n_country += 1
            if n_country >= 3: break

        top5.sort(key=lambda x: x["score"], reverse=True)

    return top5[:5]


# ── Public API ────────────────────────────────────────────────────────────────

def match_jobs(cv_data: dict, jobs: list[dict]) -> list[dict]:
    """
    Score and rank jobs against CV data.
    Applies ML scoring, experience match, and geo filtering.
    Returns top-5 with geo guarantee.
    """
    cv_loc = cv_data.get("location") or {}

    # If cv_data has no location yet, try to parse from contact
    if not cv_loc:
        from ml.model.experience import parse_location
        cv_loc = parse_location(cv_data.get("contact", ""))
        cv_data["location"] = cv_loc

    results = []
    for job in jobs:
        # ML or heuristic score
        ml = _ml_score(cv_data, job)
        scored = {**job, **(ml if ml else _heuristic_score(cv_data, job))}

        # Parse job location and apply geo bonus
        job_loc = _parse_job_location(job)
        adjusted_score, geo_info = _apply_geo_bonus(scored["score"], cv_loc, job_loc)
        scored["score"]    = adjusted_score
        scored["_geo"]     = geo_info
        scored["geo_info"] = geo_info  # exposed to frontend

        scored.pop("_cv_title", None)
        scored.pop("_job_title", None)

        results.append(scored)

    results.sort(key=lambda x: x["score"], reverse=True)

    # Apply geo filter for top-5
    top5 = _geo_filter_top5(results, cv_loc)

    return top5
