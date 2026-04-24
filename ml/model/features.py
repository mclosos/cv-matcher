"""
ml/model/features.py

Converts a (cv_data, job_data) pair into a numeric feature vector.

Features extracted:
  [0]  title_similarity         — fuzzy string match, 0-1
  [1]  title_role_overlap       — shared role keywords (senior/engineer/test/…), 0-1
  [2]  seniority_match          — same / ±1 / ±2+ level, 1/0.6/0.2/0
  [3]  buzzword_overlap_ratio   — |cv_kw ∩ job_kw| / |cv_kw|, 0-1
  [4]  buzzword_coverage        — |cv_kw ∩ job_kw| / |job_kw|, 0-1  (how much of the job we cover)
  [5]  missing_kw_ratio         — |job_kw - cv_kw| / |job_kw|, 0-1  (gap)
  [6]  desc_length_norm         — normalized job desc length (indicator of detail), 0-1
  [7]  title_in_desc            — CV title words found in job desc, 0-1
  [8]  years_exp_match          — rough years-of-exp match from desc, 0-1
  [9]  domain_overlap           — shared domain words (api/web/mobile/…), 0-1
"""

import re
from difflib import SequenceMatcher

# ── Constants ─────────────────────────────────────────────────────────────────

ROLE_WORDS = {
    "engineer", "developer", "qa", "sdet", "test", "automation",
    "backend", "frontend", "fullstack", "devops", "data", "ml",
    "senior", "lead", "principal", "staff", "architect", "manager",
    "analyst", "scientist", "platform", "infrastructure", "cloud",
}

SENIORITY_MAP = {
    "intern": 0, "trainee": 0,
    "junior": 1, "entry": 1,
    "mid": 2, "middle": 2, "medior": 2,
    "senior": 3, "sr": 3,
    "lead": 4, "staff": 4,
    "principal": 5,
    "head": 6, "director": 7,
}

DOMAIN_WORDS = {
    "api", "web", "mobile", "android", "ios", "embedded", "cloud",
    "backend", "frontend", "fullstack", "data", "ml", "ai", "streaming",
    "microservices", "distributed", "saas", "platform", "security",
}

FEATURE_NAMES = [
    "title_similarity",
    "title_role_overlap",
    "seniority_match",
    "buzzword_overlap_ratio",
    "buzzword_coverage",
    "missing_kw_ratio",
    "desc_length_norm",
    "title_in_desc",
    "years_exp_match",
    "domain_overlap",
]

N_FEATURES = len(FEATURE_NAMES)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"\b[a-zA-Z][a-zA-Z0-9+#.]*\b", text.lower()))


def _seniority_level(text: str) -> int:
    text_lower = text.lower()
    for key in sorted(SENIORITY_MAP, key=len, reverse=True):
        if key in text_lower:
            return SENIORITY_MAP[key]
    return 2  # default: mid


def _years_in_text(text: str) -> float:
    """Extract first mentioned years-of-experience requirement from job text."""
    matches = re.findall(r"(\d+)\+?\s*(?:years?|yrs?)", text, re.IGNORECASE)
    if matches:
        return float(matches[0])
    return 0.0


def _cv_years(experience: list) -> float:
    """Rough total years from CV experience entries (count of entries as proxy)."""
    # More robust: parse dates. Here: count distinct jobs as a proxy (1 job ≈ 1.5 yr)
    return min(len(experience) * 1.5, 15.0)


# ── Main ──────────────────────────────────────────────────────────────────────

def extract_features(cv_data: dict, job: dict) -> list[float]:
    """
    Returns a list of N_FEATURES floats, all in [0, 1].
    cv_data — output of cv_parser.parse_cv_pdf()
    job     — dict with keys: title, description, url, company, location
    """
    cv_title   = cv_data.get("title", cv_data.get("name", ""))
    cv_bwords  = set(cv_data.get("buzzwords", []))
    cv_exp     = cv_data.get("experience", [])
    cv_summary = cv_data.get("summary", "")
    cv_text    = f"{cv_title} {cv_summary} {' '.join(cv_bwords)}".lower()

    job_title  = job.get("title", "")
    job_desc   = job.get("description", "")
    job_text   = f"{job_title} {job_desc}".lower()

    job_tokens = _tokenize(job_text)
    cv_tokens  = _tokenize(cv_text)

    # Extract job keywords (meaningful tokens, length > 2, not stopwords)
    STOPWORDS = {"the", "and", "for", "are", "with", "you", "our", "will",
                 "have", "that", "this", "from", "your", "must", "etc",
                 "can", "may", "such", "not", "but", "has", "its"}
    job_kw = {t for t in job_tokens if len(t) > 2 and t not in STOPWORDS}
    cv_kw  = cv_bwords if cv_bwords else cv_tokens

    # ── F0: title similarity ──────────────────────────────────────────────────
    f0 = SequenceMatcher(None, cv_title.lower(), job_title.lower()).ratio()

    # ── F1: role keyword overlap ──────────────────────────────────────────────
    cv_roles  = _tokenize(cv_title) & ROLE_WORDS
    job_roles = _tokenize(job_title) & ROLE_WORDS
    if cv_roles or job_roles:
        f1 = len(cv_roles & job_roles) / max(len(cv_roles | job_roles), 1)
    else:
        f1 = 0.0

    # ── F2: seniority match ───────────────────────────────────────────────────
    cv_sen  = _seniority_level(cv_title)
    job_sen = _seniority_level(job_title)
    diff = abs(cv_sen - job_sen)
    f2 = [1.0, 0.6, 0.25, 0.0][min(diff, 3)]

    # ── F3: buzzword overlap ratio (cv perspective) ───────────────────────────
    if cv_kw:
        hits = cv_kw & job_kw
        f3 = len(hits) / len(cv_kw)
    else:
        f3 = 0.0

    # ── F4: buzzword coverage (job perspective) ───────────────────────────────
    if job_kw:
        f4 = len(cv_kw & job_kw) / len(job_kw)
    else:
        f4 = 0.0

    # ── F5: missing keyword ratio ─────────────────────────────────────────────
    if job_kw:
        f5 = len(job_kw - cv_kw) / len(job_kw)
    else:
        f5 = 0.0

    # ── F6: desc length (normalized, saturates at 3000 chars) ─────────────────
    f6 = min(len(job_desc) / 3000.0, 1.0)

    # ── F7: CV title words in job description ─────────────────────────────────
    cv_title_tokens = _tokenize(cv_title) - {"the", "a", "an", "and", "or"}
    if cv_title_tokens:
        f7 = len(cv_title_tokens & job_tokens) / len(cv_title_tokens)
    else:
        f7 = 0.0

    # ── F8: years experience match ────────────────────────────────────────────
    req_years = _years_in_text(job_desc)
    cv_years  = _cv_years(cv_exp)
    if req_years > 0:
        ratio = cv_years / req_years
        f8 = min(ratio, 1.0)  # cap at 1 (overqualified is still 1, not penalized)
    else:
        f8 = 0.75  # no requirement stated — neutral-positive

    # ── F9: domain overlap ────────────────────────────────────────────────────
    cv_domains  = cv_tokens & DOMAIN_WORDS
    job_domains = job_tokens & DOMAIN_WORDS
    if cv_domains or job_domains:
        f9 = len(cv_domains & job_domains) / max(len(cv_domains | job_domains), 1)
    else:
        f9 = 0.0

    features = [f0, f1, f2, f3, f4, f5, f6, f7, f8, f9]
    # Clamp all to [0, 1]
    return [max(0.0, min(1.0, f)) for f in features]


def missing_keywords(cv_data: dict, job: dict, top_n: int = 20) -> list[str]:
    """
    Returns job keywords that are absent from the CV.
    These are the 'gaps' to highlight in red in the UI.
    """
    cv_bwords = set(cv_data.get("buzzwords", []))
    job_text  = f"{job.get('title', '')} {job.get('description', '')}".lower()

    STOPWORDS = {"the", "and", "for", "are", "with", "you", "our", "will",
                 "have", "that", "this", "from", "your", "must", "etc",
                 "can", "may", "such", "not", "but", "has", "its", "able"}

    job_tokens = set(re.findall(r"\b[a-zA-Z][a-zA-Z0-9+#.]{2,}\b", job_text))
    job_tokens -= STOPWORDS

    missing = sorted(job_tokens - cv_bwords)

    # Score by frequency in job text (more mentions = more important)
    freq = {}
    for w in missing:
        freq[w] = len(re.findall(rf"\b{re.escape(w)}\b", job_text))

    return sorted(missing, key=lambda w: -freq.get(w, 0))[:top_n]
