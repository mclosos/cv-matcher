"""
ml/model/classifier.py
══════════════════════════════════════════════════════════════════
Binary match/no-match classifier trained on user feedback.

Works with N_FEATURES = 18 pairwise features from scorer.py.
Falls back to heuristic weighted sum if sklearn not available
or not enough samples yet.
"""

import os, json, time, logging
from pathlib import Path

import numpy as np

try:
    import joblib
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import Pipeline
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False

log = logging.getLogger(__name__)

_DATA_DIR     = Path(__file__).parent.parent / "data"
MODEL_PATH    = _DATA_DIR / "model.joblib"
SAMPLES_PATH  = _DATA_DIR / "samples.jsonl"
_DATA_DIR.mkdir(parents=True, exist_ok=True)

MIN_SAMPLES_FOR_ML = 10

# Weights for the 18 pairwise features (heuristic fallback)
# [cos_full, cos_title, cos_skills, cos_summary,
#  tfidf, ngram, jaccard,
#  kw_overlap, kw_coverage, missing(neg),
#  must_have, nice_have,
#  seniority, years, domain, edu, lang, role_overlap]
_W_HEURISTIC = np.array([
    0.12, 0.06, 0.08, 0.04,
    0.06, 0.02, 0.03,
    0.10, 0.06, -0.08,
    0.07, 0.03,
    0.08, 0.04, 0.06,
    0.04, 0.04, 0.05,
], dtype=float)


def _heuristic_score(features: list[float]) -> float:
    x = np.array(features, dtype=float)
    if len(x) != len(_W_HEURISTIC):
        # Old 10-feature model — use simple mean
        return float(np.mean(x))
    return float(np.clip(np.dot(x, _W_HEURISTIC), 0.0, 1.0))


def _load_samples():
    X, y = [], []
    if not SAMPLES_PATH.exists():
        return X, y
    with open(SAMPLES_PATH) as f:
        for line in f:
            try:
                rec = json.loads(line.strip())
                feats = rec.get("features", [])
                if feats:
                    X.append(feats)
                    y.append(int(rec["label"]))
            except Exception:
                continue
    return X, y


def _save_sample(features: list[float], label: int, meta: dict = None):
    rec = {"ts": time.time(), "features": features, "label": label, "meta": meta or {}}
    with open(SAMPLES_PATH, "a") as f:
        f.write(json.dumps(rec) + "\n")


def _load_model():
    if not SKLEARN_AVAILABLE or not MODEL_PATH.exists():
        return None
    try:
        return joblib.load(MODEL_PATH)
    except Exception as e:
        log.warning(f"Could not load model: {e}")
        return None


def _save_model(pipeline):
    if SKLEARN_AVAILABLE:
        joblib.dump(pipeline, MODEL_PATH)


def _build_pipeline():
    return Pipeline([
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(
            C=1.0, class_weight="balanced",
            max_iter=500, random_state=42,
        )),
    ])


# ── Public API ────────────────────────────────────────────────────────────────

def predict(features: list[float]) -> dict:
    pipeline = _load_model()
    if pipeline is not None and len(features) > 0:
        try:
            X = np.array(features).reshape(1, -1)
            proba = pipeline.predict_proba(X)[0]
            score = float(proba[1])
            return {"score": score, "confidence": abs(score-0.5)*2, "source": "ml"}
        except Exception as e:
            log.warning(f"ML predict failed: {e}")

    score = _heuristic_score(features)
    return {"score": score, "confidence": abs(score-0.5)*2, "source": "heuristic"}


def train(features: list[float], label: int, meta: dict = None) -> dict:
    _save_sample(features, label, meta)
    X, y = _load_samples()
    n = len(X)

    if not SKLEARN_AVAILABLE:
        return {"status": "saved", "n_samples": n,
                "note": "scikit-learn not installed — heuristic only"}
    if n < MIN_SAMPLES_FOR_ML:
        return {"status": "saved", "n_samples": n,
                "note": f"Need {MIN_SAMPLES_FOR_ML - n} more samples before ML training"}
    if len(set(y)) < 2:
        return {"status": "saved", "n_samples": n,
                "note": "Need both match + no-match samples to train"}

    # Filter to consistent feature length (handle legacy 10-feat samples)
    target_len = len(features)
    X_f = [x for x in X if len(x) == target_len]
    y_f = [y[i] for i, x in enumerate(X) if len(x) == target_len]

    if len(X_f) < MIN_SAMPLES_FOR_ML or len(set(y_f)) < 2:
        return {"status": "saved", "n_samples": n,
                "note": f"Need more samples with current feature set ({target_len} features)"}

    try:
        pipeline = _build_pipeline()
        pipeline.fit(np.array(X_f), np.array(y_f))
        _save_model(pipeline)
        preds = pipeline.predict(np.array(X_f))
        acc = float(np.mean(preds == np.array(y_f)))
        return {
            "status": "trained", "n_samples": n,
            "n_match": y_f.count(1), "n_no_match": y_f.count(0),
            "train_accuracy": round(acc * 100, 1),
            "note": f"Retrained on {len(X_f)} samples (acc: {acc:.0%})",
        }
    except Exception as e:
        log.error(f"Training failed: {e}")
        return {"status": "error", "error": str(e), "n_samples": n}


def model_stats() -> dict:
    X, y = _load_samples()
    pipeline = _load_model()
    has_ml = pipeline is not None
    stats = {
        "n_samples": len(X), "n_match": y.count(1) if y else 0,
        "n_no_match": y.count(0) if y else 0,
        "model_ready": has_ml, "sklearn_available": SKLEARN_AVAILABLE,
        "source": "ml" if has_ml else "heuristic",
        "min_samples_for_ml": MIN_SAMPLES_FOR_ML,
    }
    if has_ml and SKLEARN_AVAILABLE and len(X) > 0:
        try:
            target_len = len(X[-1]) if X else 0
            X_f = [x for x in X if len(x) == target_len]
            y_f = [y[i] for i, x in enumerate(X) if len(x) == target_len]
            if X_f:
                preds = pipeline.predict(np.array(X_f))
                stats["train_accuracy"] = round(float(np.mean(preds == np.array(y_f))) * 100, 1)
        except Exception:
            pass
    return stats


def init_model():
    """Seed with synthetic samples if first run."""
    if SAMPLES_PATH.exists():
        return

    log.info("Seeding model with synthetic baseline samples…")
    from ml.model.scorer import PAIRWISE_FEATURE_NAMES
    n = len(PAIRWISE_FEATURE_NAMES)  # 18

    # Synthetic labelled feature vectors (hand-crafted)
    # [cos_full, cos_title, cos_skills, cos_summary,
    #  tfidf, ngram, jaccard,
    #  kw_overlap, kw_coverage, missing,
    #  must_have, nice_have,
    #  seniority, years, domain, edu, lang, role_overlap]
    synthetic = [
        # Strong matches (label=1)
        ([0.88,0.85,0.82,0.80, 0.70,0.55,0.60, 0.75,0.60,0.25, 0.85,0.70, 1.0,1.0,0.80,0.80,0.80,0.85], 1),
        ([0.82,0.78,0.76,0.74, 0.65,0.48,0.55, 0.70,0.55,0.30, 0.80,0.65, 1.0,0.9,0.75,0.75,0.80,0.80], 1),
        ([0.76,0.72,0.70,0.68, 0.60,0.44,0.50, 0.65,0.50,0.35, 0.75,0.60, 0.6,0.8,0.70,0.70,0.80,0.75], 1),
        ([0.72,0.68,0.65,0.64, 0.58,0.42,0.48, 0.62,0.48,0.38, 0.72,0.58, 1.0,1.0,0.65,0.65,0.75,0.70], 1),
        ([0.68,0.64,0.62,0.60, 0.55,0.40,0.45, 0.60,0.46,0.40, 0.70,0.55, 0.6,0.7,0.62,0.62,0.75,0.65], 1),
        ([0.64,0.60,0.58,0.57, 0.52,0.38,0.42, 0.58,0.44,0.42, 0.68,0.52, 1.0,0.9,0.60,0.60,0.70,0.62], 1),
        ([0.58,0.55,0.52,0.50, 0.48,0.35,0.40, 0.55,0.42,0.45, 0.65,0.50, 0.6,0.8,0.55,0.55,0.70,0.58], 1),
        ([0.54,0.50,0.48,0.46, 0.45,0.32,0.38, 0.52,0.40,0.48, 0.62,0.48, 1.0,0.7,0.52,0.52,0.65,0.55], 1),
        ([0.50,0.46,0.44,0.42, 0.42,0.30,0.35, 0.50,0.38,0.50, 0.60,0.45, 0.6,0.6,0.50,0.50,0.65,0.52], 1),
        ([0.45,0.42,0.40,0.38, 0.40,0.28,0.32, 0.48,0.36,0.52, 0.58,0.42, 1.0,0.9,0.48,0.48,0.60,0.50], 1),
        # Poor matches (label=0)
        ([0.12,0.10,0.08,0.10, 0.08,0.05,0.06, 0.10,0.08,0.90, 0.15,0.10, 0.0,0.3,0.10,0.30,0.40,0.10], 0),
        ([0.18,0.15,0.12,0.14, 0.12,0.08,0.09, 0.15,0.12,0.85, 0.20,0.15, 0.0,0.2,0.15,0.35,0.45,0.15], 0),
        ([0.22,0.19,0.16,0.18, 0.15,0.10,0.12, 0.18,0.15,0.82, 0.25,0.18, 0.25,0.4,0.20,0.40,0.50,0.20], 0),
        ([0.26,0.22,0.20,0.22, 0.18,0.12,0.14, 0.20,0.18,0.80, 0.28,0.20, 0.0,0.3,0.22,0.40,0.50,0.22], 0),
        ([0.30,0.26,0.24,0.26, 0.22,0.15,0.18, 0.22,0.20,0.78, 0.30,0.22, 0.25,0.5,0.25,0.45,0.55,0.25], 0),
        ([0.20,0.18,0.15,0.18, 0.14,0.09,0.11, 0.16,0.14,0.84, 0.22,0.16, 0.0,0.2,0.18,0.35,0.45,0.18], 0),
        ([0.15,0.12,0.10,0.12, 0.10,0.06,0.08, 0.12,0.10,0.88, 0.18,0.12, 0.0,0.1,0.12,0.30,0.40,0.12], 0),
        # Tricky: high cosine but wrong seniority
        ([0.72,0.70,0.68,0.66, 0.62,0.45,0.50, 0.68,0.52,0.38, 0.72,0.55, 0.0,0.3,0.65,0.65,0.70,0.68], 0),
        ([0.68,0.65,0.63,0.62, 0.58,0.42,0.47, 0.64,0.49,0.41, 0.68,0.52, 0.25,0.4,0.62,0.62,0.68,0.64], 0),
        # Tricky: good role but huge skill gap
        ([0.75,0.72,0.15,0.68, 0.25,0.12,0.18, 0.12,0.10,0.88, 0.20,0.12, 1.0,0.5,0.50,0.60,0.65,0.70], 0),
    ]

    for features, label in synthetic:
        _save_sample(features, label, {"synthetic": True})

    if SKLEARN_AVAILABLE:
        X = [s[0] for s in synthetic]
        y = [s[1] for s in synthetic]
        try:
            pipeline = _build_pipeline()
            pipeline.fit(np.array(X), np.array(y))
            _save_model(pipeline)
            log.info(f"Initial model trained on {len(synthetic)} synthetic samples")
        except Exception as e:
            log.error(f"Initial training failed: {e}")
