"""
ml/api/routes.py  —  Flask Blueprint for ML Playground
"""

import sys, os, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from pathlib import Path
from flask import Blueprint, request, jsonify, render_template, send_from_directory

from backend.cv_parser import parse_cv_pdf
from ml.model.features   import FEATURE_NAMES
from ml.model.classifier import predict, train, model_stats, init_model
from ml.model.job_scraper import scrape_job_url

# Bootstrap model on import
init_model()

# Absolute paths — resolve relative to THIS file, not cwd
_HERE            = Path(__file__).resolve().parent          # ml/api/
_PLAYGROUND_DIR  = _HERE.parent / "playground"
_TEMPLATES_DIR   = _PLAYGROUND_DIR / "templates"
_STATIC_DIR      = _PLAYGROUND_DIR / "static"

ml_bp = Blueprint(
    "ml",
    __name__,
    template_folder=str(_TEMPLATES_DIR),
    # No static_folder on the blueprint — we serve via explicit route below
    url_prefix="/ml",
)


# ── Static files (CSS / JS) ───────────────────────────────────────────────────

@ml_bp.route("/static/<path:filename>")
def ml_static(filename):
    """Serve playground static assets from ml/playground/static/"""
    return send_from_directory(str(_STATIC_DIR), filename)


# ── Playground UI ─────────────────────────────────────────────────────────────

@ml_bp.route("/")
@ml_bp.route("/playground")
def playground():
    return render_template("playground.html")


# ── Analyze ───────────────────────────────────────────────────────────────────

@ml_bp.route("/analyze", methods=["POST"])
def analyze():
    if "file" not in request.files:
        return jsonify({"error": "No CV file uploaded"}), 400
    if "job_url" not in request.form:
        return jsonify({"error": "job_url is required"}), 400

    file    = request.files["file"]
    job_url = request.form["job_url"].strip()

    if not file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF supported"}), 400
    if not job_url.startswith("http"):
        return jsonify({"error": "Invalid job URL"}), 400

    # Parse CV
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        file.save(tmp.name)
        try:
            cv_data = parse_cv_pdf(tmp.name)
        except Exception as e:
            return jsonify({"error": f"CV parse failed: {e}"}), 422
        finally:
            try: os.unlink(tmp.name)
            except: pass

    # Scrape job
    job = scrape_job_url(job_url)
    if job.get("error") and not job.get("description"):
        return jsonify({"error": f"Could not fetch job: {job['error']}"}), 422

    # Score
    from ml.model.scorer import score_pair
    from ml.model.keyword_extractor import missing_keywords_smart, matched_keywords_smart
    result  = score_pair(cv_data, job)
    missing = missing_keywords_smart(cv_data, job, top_n=20)
    matched = matched_keywords_smart(cv_data, job)

    return jsonify({
        "job": {
            "title":        job.get("title", ""),
            "company":      job.get("company", ""),
            "location":     job.get("location", ""),
            "url":          job_url,
            "desc_preview": job.get("description", "")[:600],
        },
        "cv": {
            "name":     cv_data.get("name", ""),
            "title":    cv_data.get("title", ""),
            "buzzwords": cv_data.get("buzzwords", []),
        },
        "prediction":       result["prediction"],
        "features":         result["features"],
        "feature_groups":   result.get("feature_groups", {}),
        "mode":             result.get("mode", "hybrid"),
        "matched_keywords": matched,   # list of {word, score, category, freq}
        "missing_keywords": missing,   # list of {word, score, category, freq}
        "_features_cache":  result["raw_features"],
        "_meta": {
            "cv_title":  cv_data.get("title", ""),
            "job_title": job.get("title", ""),
            "job_url":   job_url,
        },
    })


# ── Feedback / Training ───────────────────────────────────────────────────────

@ml_bp.route("/feedback", methods=["POST"])
def feedback():
    data     = request.json or {}
    features = data.get("features")
    label    = data.get("label")
    score    = data.get("score", None)
    meta     = data.get("meta", {})

    if features is None or label is None:
        return jsonify({"error": "features and label are required"}), 400
    if label not in (0, 1):
        return jsonify({"error": "label must be 0 or 1"}), 400

    meta["user_score"] = score
    result = train(features, label, meta)
    return jsonify({"message": "Feedback saved!", "training": result})


# ── Stats ─────────────────────────────────────────────────────────────────────

@ml_bp.route("/stats", methods=["GET"])
def stats():
    return jsonify(model_stats())


# ── Samples ───────────────────────────────────────────────────────────────────

@ml_bp.route("/samples", methods=["GET"])
def samples():
    import json
    from ml.model.classifier import SAMPLES_PATH
    result = []
    if SAMPLES_PATH.exists():
        with open(SAMPLES_PATH) as f:
            for line in f:
                try:
                    rec = json.loads(line.strip())
                    if rec.get("meta", {}).get("synthetic"):
                        continue
                    result.append({
                        "ts":      rec.get("ts"),
                        "label":   rec.get("label"),
                        "meta":    rec.get("meta", {}),
                        "features": rec.get("features"),
                    })
                except: pass
    return jsonify({"samples": result, "count": len(result)})
