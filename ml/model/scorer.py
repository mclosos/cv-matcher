"""
ml/model/scorer.py
══════════════════════════════════════════════════════════════════
Tri-mode resume ↔ job scoring engine.

Mode 1 — LEXICAL:   TF-IDF + LSA + cosine similarity
Mode 2 — DENSE:     sentence-transformers bi-encoder + cosine
Mode 3 — HYBRID:    dense embeddings + pairwise feature engineering
                    → LogisticRegression classification head

Architecture (inspired by bi-encoder / cross-encoder literature):
  ┌─────────────┐   ┌─────────────┐
  │  CV text    │   │  Job text   │
  └──────┬──────┘   └──────┬──────┘
         │ encode           │ encode
         ▼                  ▼
    emb_cv (768d)     emb_job (768d)
         └──────┬───────────┘
                │ pairwise features (cosine, coverage, gaps…)
                ▼
         sklearn LR head  →  match_score ∈ [0,1]

Falls back gracefully:
  sentence-transformers not installed → lexical only
  sklearn not installed               → cosine only
"""

from __future__ import annotations

import re
import logging
import numpy as np
from pathlib import Path
from functools import lru_cache
from typing import Literal

log = logging.getLogger(__name__)

# Import normalizer and experience modules (lazy to avoid circular)
def _get_normalizer():
    from ml.model.keyword_normalizer import normalize_set, extract_all_phrases
    return normalize_set, extract_all_phrases

def _get_experience():
    from ml.model.experience import experience_match_score
    return experience_match_score

# ── Paths ─────────────────────────────────────────────────────────────────────
_DATA_DIR = Path(__file__).parent.parent / "data"
_DATA_DIR.mkdir(parents=True, exist_ok=True)

# ── Optional dependency flags ─────────────────────────────────────────────────
try:
    from sentence_transformers import SentenceTransformer
    _ST_AVAILABLE = True
except ImportError:
    _ST_AVAILABLE = False
    log.warning("sentence-transformers not installed — dense mode unavailable")

try:
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import Pipeline
    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import TfidfVectorizer
    import joblib
    _SK_AVAILABLE = True
except ImportError:
    _SK_AVAILABLE = False
    log.warning("scikit-learn not installed — falling back to cosine only")


# ══════════════════════════════════════════════════════════════════════════════
#  ENCODER (singleton, lazy-loaded)
# ══════════════════════════════════════════════════════════════════════════════

_ENCODER_MODEL_NAME = "all-MiniLM-L6-v2"   # 22MB, fast, multilingual-ish
_encoder: "SentenceTransformer | None" = None

def _get_encoder() -> "SentenceTransformer | None":
    global _encoder
    if _encoder is not None:
        return _encoder
    if not _ST_AVAILABLE:
        return None
    try:
        log.info(f"Loading encoder: {_ENCODER_MODEL_NAME}")
        _encoder = SentenceTransformer(_ENCODER_MODEL_NAME)
        log.info("Encoder loaded ✓")
        return _encoder
    except Exception as e:
        log.error(f"Failed to load encoder: {e}")
        return None


def encode(text: str) -> np.ndarray | None:
    """Encode a single text string to a dense vector. Returns None if unavailable."""
    enc = _get_encoder()
    if enc is None:
        return None
    try:
        vec = enc.encode(text, normalize_embeddings=True, show_progress_bar=False)
        return vec.astype(np.float32)
    except Exception as e:
        log.error(f"encode() failed: {e}")
        return None


def encode_batch(texts: list[str]) -> np.ndarray | None:
    enc = _get_encoder()
    if enc is None:
        return None
    try:
        vecs = enc.encode(texts, normalize_embeddings=True,
                          show_progress_bar=False, batch_size=32)
        return vecs.astype(np.float32)
    except Exception as e:
        log.error(f"encode_batch() failed: {e}")
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  TEXT PREPARATION
# ══════════════════════════════════════════════════════════════════════════════

_STOPWORDS = {
    "the","and","for","are","with","you","our","will","have","that","this",
    "from","your","must","etc","can","may","such","not","but","has","its",
    "able","they","their","also","more","been","than","some","into","over",
    "which","when","what","where","who","how","all","any","each","both",
    "being","those","after","before","through","during","about","against",
    "between","under","above","should","would","could","were","was","had",
}

def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)           # strip HTML
    text = re.sub(r"[^\w\s+#.]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def _tokens(text: str, min_len: int = 2) -> set[str]:
    return {t for t in re.findall(r"\b\w[\w+#.]*\b", _clean(text))
            if len(t) >= min_len and t not in _STOPWORDS}


def _cv_sections(cv_data: dict) -> dict[str, str]:
    """Extract named text sections from parsed CV."""
    tech_flat = " ".join(
        item
        for items in cv_data.get("tech_skills", {}).values()
        for item in items
    )
    exp_flat = " ".join(
        f"{j.get('title','')} {' '.join(j.get('description',[]))}"
        for j in cv_data.get("experience", [])
    )
    return {
        "full":     f"{cv_data.get('summary','')} {tech_flat} {exp_flat}",
        "title":    cv_data.get("title", cv_data.get("name", "")),
        "skills":   tech_flat,
        "summary":  cv_data.get("summary", ""),
        "keywords": " ".join(cv_data.get("buzzwords", [])),
    }


def _job_sections(job: dict) -> dict[str, str]:
    desc = job.get("description", "")
    return {
        "full":    f"{job.get('title','')} {desc}",
        "title":   job.get("title", ""),
        "desc":    desc,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  LEXICAL SCORING  (TF-IDF + LSA)
# ══════════════════════════════════════════════════════════════════════════════

@lru_cache(maxsize=1)
def _get_tfidf():
    """Lazy singleton TF-IDF vectorizer (fitted on first use)."""
    if not _SK_AVAILABLE:
        return None, None
    tfidf = TfidfVectorizer(
        ngram_range=(1, 2),
        max_features=8000,
        sublinear_tf=True,
        min_df=1,
    )
    svd = TruncatedSVD(n_components=128, random_state=42)
    return tfidf, svd


def _lexical_score(cv_text: str, job_text: str) -> float:
    """TF-IDF cosine similarity between CV and job text."""
    if not _SK_AVAILABLE:
        # raw token overlap fallback
        cv_t  = _tokens(cv_text)
        job_t = _tokens(job_text)
        if not cv_t or not job_t: return 0.0
        return len(cv_t & job_t) / len(cv_t | job_t)

    tfidf, _ = _get_tfidf()
    try:
        mat = tfidf.fit_transform([cv_text, job_text])
        # cosine of unit-normalized TF-IDF vectors
        a, b = mat[0], mat[1]
        denom = (a.multiply(a).sum() ** 0.5) * (b.multiply(b).sum() ** 0.5)
        if denom == 0: return 0.0
        return float(a.dot(b.T).toarray()[0, 0] / denom)
    except Exception as e:
        log.warning(f"lexical_score failed: {e}")
        return 0.0


# ══════════════════════════════════════════════════════════════════════════════
#  PAIRWISE FEATURE ENGINEERING
# ══════════════════════════════════════════════════════════════════════════════

_SENIORITY_MAP = {
    "intern":0,"trainee":0,"junior":1,"entry":1,
    "mid":2,"middle":2,"medior":2,
    "senior":3,"sr":3,"lead":4,"staff":4,
    "principal":5,"head":6,"director":7,
}

_DOMAIN_WORDS = {
    "api","web","mobile","android","ios","embedded","cloud","backend",
    "frontend","fullstack","data","ml","ai","streaming","microservices",
    "distributed","saas","platform","security","devops","testing","qa",
}

def _cosine(a: np.ndarray | None, b: np.ndarray | None) -> float:
    if a is None or b is None: return 0.0
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom < 1e-9: return 0.0
    return float(np.dot(a, b) / denom)

def _seniority(text: str) -> int:
    tl = text.lower()
    for k in sorted(_SENIORITY_MAP, key=len, reverse=True):
        if k in tl: return _SENIORITY_MAP[k]
    return 2

def _years_in(text: str) -> float:
    m = re.findall(r"(\d+)\+?\s*(?:years?|yrs?)", text, re.I)
    return float(m[0]) if m else 0.0

def _cv_years(cv_data: dict) -> float:
    return min(len(cv_data.get("experience", [])) * 1.5, 15.0)

def _ngram_overlap(a: str, b: str, n: int = 3) -> float:
    """Character n-gram Jaccard overlap."""
    def ngrams(s): return {s[i:i+n] for i in range(len(s)-n+1)}
    ga, gb = ngrams(_clean(a)), ngrams(_clean(b))
    if not ga or not gb: return 0.0
    return len(ga & gb) / len(ga | gb)

def _must_have_coverage(cv_tokens: set, job_text: str) -> float:
    """Fraction of 'required' job keywords found in CV."""
    req_matches = re.findall(
        r"(?:required|must.have|essential)[:\s]+([^\.\n]{10,120})",
        job_text, re.I
    )
    if not req_matches: return 0.75  # neutral if no explicit requirements
    req_tokens = _tokens(" ".join(req_matches))
    if not req_tokens: return 0.75
    return len(cv_tokens & req_tokens) / len(req_tokens)

def _nice_to_have_coverage(cv_tokens: set, job_text: str) -> float:
    """Fraction of 'preferred' keywords found in CV."""
    pref_matches = re.findall(
        r"(?:preferred|nice.to.have|bonus|plus)[:\s]+([^\.\n]{10,120})",
        job_text, re.I
    )
    if not pref_matches: return 0.5
    pref_tokens = _tokens(" ".join(pref_matches))
    if not pref_tokens: return 0.5
    return len(cv_tokens & pref_tokens) / len(pref_tokens)

def _education_match(cv_data: dict, job_text: str) -> float:
    edu_text = " ".join(cv_data.get("education", [])).lower()
    edu_keywords = {
        "bachelor", "master", "phd", "degree", "university", "college",
        "computer science", "engineering", "information technology",
    }
    job_edu_tokens = _tokens(job_text) & edu_keywords
    cv_edu_tokens  = _tokens(edu_text) & edu_keywords
    if not job_edu_tokens: return 0.75  # no education req stated
    overlap = cv_edu_tokens & job_edu_tokens
    return min(1.0, len(overlap) / max(len(job_edu_tokens), 1) + 0.3)

def _language_match(cv_data: dict, job_text: str) -> float:
    langs = cv_data.get("languages", [])
    lang_text = " ".join(langs).lower()
    lang_words = {"english","german","french","spanish","russian","dutch","polish"}
    job_lang = _tokens(job_text) & lang_words
    cv_lang  = _tokens(lang_text) & lang_words
    if not job_lang: return 0.8
    return min(1.0, len(cv_lang & job_lang) / len(job_lang) + 0.2)



def _cv_experience_years(cv_data: dict) -> float:
    """
    Calculate candidate's relevant experience years.
    Finds the earliest relevant job, counts years to now.
    """
    import datetime
    experience = cv_data.get("experience", [])
    if not experience:
        return 0.0

    earliest_year = None
    for job in experience:
        period = job.get("period", "")
        # Extract start year from "MM.YYYY – ..." or "YYYY – ..."
        m = re.search(r"\b(20\d{2}|19\d{2})\b", period)
        if m:
            yr = int(m.group(1))
            if earliest_year is None or yr < earliest_year:
                earliest_year = yr

    if not earliest_year:
        # Fallback: count jobs * 1.5 years
        return min(len(experience) * 1.5, 15.0)

    current_year = datetime.datetime.now().year
    return float(max(0, current_year - earliest_year))


def _job_required_years(job_text: str) -> tuple[float, float]:
    """
    Extract required experience range from job description.
    Returns (min_years, max_years). 0,0 if not found.
    Handles: "3+ years", "3-5 years", "at least 3 years", "5 years of experience"
    """
    text = job_text.lower()

    # Pattern: "3-5 years" or "3 to 5 years"
    m = re.search(r"(\d+)\s*(?:[-–]|to)\s*(\d+)\s*(?:years?|yrs?)", text)
    if m:
        return float(m.group(1)), float(m.group(2))

    # Pattern: "3+ years" or "at least 3 years" or "minimum 3 years"
    m = re.search(r"(?:at least|minimum|min\.?|\d+)\+?\s*(\d+)\s*(?:years?|yrs?)", text)
    if m:
        yr = float(m.group(1))
        return yr, yr + 3  # assume open-ended: min to min+3

    # Pattern: "5 years of experience"
    m = re.search(r"(\d+)\s*(?:years?|yrs?)\s*(?:of\s+)?(?:experience|exp)", text)
    if m:
        yr = float(m.group(1))
        return yr, yr + 2

    return 0.0, 0.0


def _experience_match_score(cv_data: dict, job_text: str) -> float:
    """
    Returns 0-1 score for years-of-experience match.
    - cv_years >= job_min → 1.0 (full match)
    - cv_years in [job_min-1, job_min) → 0.7 (close)
    - cv_years < job_min-2 → 0.2 (underqualified)
    - No requirement stated → 0.75 (neutral)
    """
    cv_years = _cv_experience_years(cv_data)
    min_req, max_req = _job_required_years(job_text)

    if min_req == 0 and max_req == 0:
        return 0.75  # no requirement — neutral

    if cv_years >= min_req:
        return 1.0
    gap = min_req - cv_years
    if gap <= 1:
        return 0.7
    if gap <= 2:
        return 0.45
    return 0.2

PAIRWISE_FEATURE_NAMES = [
    # Dense
    "cos_full_full",         # 0  cosine(emb_cv_full, emb_job_full)
    "cos_title_title",       # 1  cosine(emb_cv_title, emb_job_title)
    "cos_skills_desc",       # 2  cosine(emb_cv_skills, emb_job_desc)
    "cos_summary_full",      # 3  cosine(emb_cv_summary, emb_job_full)
    # Lexical
    "tfidf_cosine",          # 4  TF-IDF cosine
    "char_ngram_overlap",    # 5  char 3-gram Jaccard
    "token_jaccard",         # 6  token Jaccard
    # Coverage
    "kw_overlap_ratio",      # 7  |cv_kw ∩ job_kw| / |cv_kw|
    "kw_coverage_ratio",     # 8  |cv_kw ∩ job_kw| / |job_kw|
    "missing_kw_ratio",      # 9  |job_kw - cv_kw| / |job_kw|   (gap)
    "must_have_coverage",    # 10
    "nice_to_have_coverage", # 11
    # Structured
    "seniority_match",       # 12 1/0.6/0.25/0 depending on level diff
    "years_exp_match",       # 13
    "domain_overlap",        # 14
    "education_match",       # 15
    "language_match",        # 16
    "title_role_overlap",    # 17 shared role-words (engineer/qa/lead…)
]

N_PAIRWISE = len(PAIRWISE_FEATURE_NAMES)

_ROLE_WORDS = {
    "engineer","developer","qa","sdet","test","automation","backend",
    "frontend","fullstack","devops","data","ml","senior","lead","principal",
    "staff","architect","manager","analyst","scientist","platform","cloud",
}

def extract_pairwise_features(cv_data: dict, job: dict) -> list[float]:
    """
    Extract all pairwise features for a (cv, job) pair.
    Returns list of N_PAIRWISE floats in [0, 1].
    """
    cv_sec  = _cv_sections(cv_data)
    job_sec = _job_sections(job)

    # Encode all needed texts in one batch (efficient)
    texts_to_encode = [
        cv_sec["full"], cv_sec["title"], cv_sec["skills"], cv_sec["summary"],
        job_sec["full"], job_sec["title"], job_sec["desc"],
    ]
    embs = encode_batch(texts_to_encode)  # (7, dim) or None

    if embs is not None:
        emb_cv_full, emb_cv_title, emb_cv_skills, emb_cv_summary = embs[:4]
        emb_job_full, emb_job_title, emb_job_desc                 = embs[4:]
    else:
        emb_cv_full = emb_cv_title = emb_cv_skills = emb_cv_summary = None
        emb_job_full = emb_job_title = emb_job_desc = None

    cv_tokens  = _tokens(cv_sec["full"])
    job_tokens = _tokens(job_sec["full"])
    cv_kw  = set(cv_data.get("buzzwords", [])) or cv_tokens
    job_kw = {t for t in job_tokens if len(t) > 2}

    # ── Dense features ────────────────────────────────────────────────────────
    f0  = _cosine(emb_cv_full,    emb_job_full)
    f1  = _cosine(emb_cv_title,   emb_job_title)
    f2  = _cosine(emb_cv_skills,  emb_job_desc)
    f3  = _cosine(emb_cv_summary, emb_job_full)

    # ── Lexical features ──────────────────────────────────────────────────────
    f4  = _lexical_score(cv_sec["full"], job_sec["full"])
    f5  = _ngram_overlap(cv_sec["full"], job_sec["full"], n=3)
    f6  = (len(cv_tokens & job_tokens) / len(cv_tokens | job_tokens)
           if cv_tokens or job_tokens else 0.0)

    # ── Coverage features ─────────────────────────────────────────────────────
    f7  = len(cv_kw & job_kw) / max(len(cv_kw), 1)
    f8  = len(cv_kw & job_kw) / max(len(job_kw), 1)
    f9  = len(job_kw - cv_kw)  / max(len(job_kw), 1)
    f10 = _must_have_coverage(cv_tokens, job_sec["full"])
    f11 = _nice_to_have_coverage(cv_tokens, job_sec["full"])

    # ── Structured features ───────────────────────────────────────────────────
    cv_sen  = _seniority(cv_sec["title"])
    job_sen = _seniority(job_sec["title"])
    diff    = abs(cv_sen - job_sen)
    f12     = [1.0, 0.6, 0.25, 0.0][min(diff, 3)]

    req_yrs = _years_in(job_sec["full"])
    cv_yrs  = _cv_years(cv_data)
    f13     = min(cv_yrs / req_yrs, 1.0) if req_yrs > 0 else 0.75

    cv_dom  = cv_tokens & _DOMAIN_WORDS
    job_dom = job_tokens & _DOMAIN_WORDS
    f14     = len(cv_dom & job_dom) / max(len(cv_dom | job_dom), 1) if (cv_dom or job_dom) else 0.0

    f15 = _education_match(cv_data, job_sec["full"])
    f16 = _language_match(cv_data, job_sec["full"])

    cv_roles  = _tokens(cv_sec["title"]) & _ROLE_WORDS
    job_roles = _tokens(job_sec["title"]) & _ROLE_WORDS
    f17 = (len(cv_roles & job_roles) / max(len(cv_roles | job_roles), 1)
           if (cv_roles or job_roles) else 0.0)

    raw = [f0,f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13,f14,f15,f16,f17]
    return [max(0.0, min(1.0, float(v))) for v in raw]


def missing_keywords(cv_data: dict, job: dict, top_n: int = 20) -> list[str]:
    """Smart-filtered missing keywords — delegates to keyword_extractor."""
    from ml.model.keyword_extractor import missing_keywords_smart
    results = missing_keywords_smart(cv_data, job, top_n=top_n)
    return [r["word"] for r in results]


# ══════════════════════════════════════════════════════════════════════════════
#  THREE SCORING MODES
# ══════════════════════════════════════════════════════════════════════════════

def _score_lexical(cv_data: dict, job: dict) -> dict:
    cv_sec  = _cv_sections(cv_data)
    job_sec = _job_sections(job)
    raw  = _lexical_score(cv_sec["full"], job_sec["full"])
    f5   = _ngram_overlap(cv_sec["full"], job_sec["full"])
    cv_t = _tokens(cv_sec["full"]); job_t = _tokens(job_sec["full"])
    f6   = len(cv_t & job_t) / max(len(cv_t | job_t), 1)
    score = (raw * 0.5 + f5 * 0.25 + f6 * 0.25)
    return {
        "score":      round(score, 4),
        "confidence": abs(score - 0.5) * 2,
        "source":     "lexical",
        "detail": {"tfidf_cosine": raw, "char_ngram": f5, "token_jaccard": f6},
    }


def _score_dense(cv_data: dict, job: dict) -> dict:
    cv_sec  = _cv_sections(cv_data)
    job_sec = _job_sections(job)
    embs = encode_batch([cv_sec["full"], job_sec["full"],
                          cv_sec["title"], job_sec["title"],
                          cv_sec["skills"], job_sec["desc"]])
    if embs is None:
        return _score_lexical(cv_data, job) | {"source": "lexical_fallback"}
    cos_full   = _cosine(embs[0], embs[1])
    cos_title  = _cosine(embs[2], embs[3])
    cos_skills = _cosine(embs[4], embs[5])
    score = cos_full * 0.5 + cos_title * 0.25 + cos_skills * 0.25
    return {
        "score":      round(float(score), 4),
        "confidence": abs(float(score) - 0.5) * 2,
        "source":     "dense",
        "detail": {
            "cos_full":   round(float(cos_full), 4),
            "cos_title":  round(float(cos_title), 4),
            "cos_skills": round(float(cos_skills), 4),
        },
    }


def _score_hybrid(cv_data: dict, job: dict) -> dict:
    features = extract_pairwise_features(cv_data, job)

    # Try ML classifier first
    from ml.model.classifier import predict as clf_predict
    clf_result = clf_predict(features)

    # Always compute a weighted fallback for comparison
    # Weights tuned for the 18 features
    W = np.array([
        0.12, 0.06, 0.08, 0.05,   # dense cosines
        0.06, 0.03, 0.04,          # lexical
        0.10, 0.06, -0.08,         # coverage + gap penalty
        0.07, 0.04,                # must/nice-to-have
        0.08, 0.04, 0.06,          # seniority, years, domain
        0.04, 0.04, 0.05,          # edu, lang, role-overlap
    ])
    raw_score = float(np.dot(W, features))
    raw_score = max(0.0, min(1.0, raw_score))

    # Use ML score if model is trained, else rule-based
    final_score = clf_result["score"] if clf_result["source"] == "ml" else raw_score
    source = clf_result["source"]   # "ml" or "heuristic"

    # Group features for UI display
    groups = {
        "Dense Similarity": {
            name: round(val, 4)
            for name, val in zip(PAIRWISE_FEATURE_NAMES[:4], features[:4])
        },
        "Lexical": {
            name: round(val, 4)
            for name, val in zip(PAIRWISE_FEATURE_NAMES[4:7], features[4:7])
        },
        "Keyword Coverage": {
            name: round(val, 4)
            for name, val in zip(PAIRWISE_FEATURE_NAMES[7:12], features[7:12])
        },
        "Structured": {
            name: round(val, 4)
            for name, val in zip(PAIRWISE_FEATURE_NAMES[12:], features[12:])
        },
    }

    return {
        "score":      round(final_score, 4),
        "confidence": abs(final_score - 0.5) * 2,
        "source":     source,
        "rule_score": round(raw_score, 4),
        "detail":     groups,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  PUBLIC API
# ══════════════════════════════════════════════════════════════════════════════

Mode = Literal["lexical", "dense", "hybrid"]

def score_pair(cv_data: dict, job: dict, mode: Mode = "hybrid") -> dict:
    """
    Score a (cv_data, job) pair.
    Returns:
      prediction     — {score, confidence, source}
      features       — {name: value} dict for UI
      feature_groups — grouped for display
      raw_features   — list[float] for classifier training
      mode           — which mode was used
    """
    if mode == "lexical":
        pred = _score_lexical(cv_data, job)
        feats_list = []
        feats_named = pred.get("detail", {})
        groups = {"Lexical": feats_named}
    elif mode == "dense":
        pred = _score_dense(cv_data, job)
        feats_list = []
        feats_named = pred.get("detail", {})
        groups = {"Dense": feats_named}
    else:  # hybrid (default)
        pred = _score_hybrid(cv_data, job)
        feats_list = extract_pairwise_features(cv_data, job)
        feats_named = {
            name: round(val, 4)
            for name, val in zip(PAIRWISE_FEATURE_NAMES, feats_list)
        }
        groups = pred.get("detail", {})

    return {
        "prediction":     {
            "score":      pred["score"],
            "confidence": round(pred.get("confidence", 0), 4),
            "source":     pred.get("source", mode),
        },
        "features":       feats_named,
        "feature_groups": groups,
        "raw_features":   feats_list,
        "mode":           mode,
    }
