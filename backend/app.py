import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS

from backend.cv_parser import parse_cv_pdf
from backend.matcher   import match_jobs
from scrapers.registry import get_scraper, detect_site, SUPPORTED_SITES
from ml.api.routes     import ml_bp
from scheduler.routes  import sched_bp   # single source of truth

app = Flask(
    __name__,
    template_folder="../frontend/templates",
    static_folder="../frontend/static",
)
CORS(app)
app.register_blueprint(ml_bp)
app.register_blueprint(sched_bp)


# ── Startup: restore scheduled tasks ──────────────────────────────────────────
try:
    from scheduler.engine import restore_task_on_startup
    restore_task_on_startup()
except Exception as e:
    import logging
    logging.getLogger(__name__).warning(f"Could not restore scheduler: {e}")


# ── UI ─────────────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")


# ── Site meta ──────────────────────────────────────────────────────────────────
@app.route("/api/supported-sites", methods=["GET"])
def supported_sites():
    return jsonify(SUPPORTED_SITES)


@app.route("/api/validate-url", methods=["POST"])
def validate_url():
    data = request.json or {}
    url  = data.get("url", "").strip()
    if not url:
        return jsonify({"valid": False, "supported": False, "site": None, "error": "URL is empty"})
    if not url.startswith(("http://", "https://")):
        return jsonify({"valid": False, "supported": False, "site": None,
                        "error": "URL must start with http(s)://"})
    from urllib.parse import urlparse
    if not urlparse(url).netloc:
        return jsonify({"valid": False, "supported": False, "site": None, "error": "Invalid URL"})
    site = detect_site(url)
    return jsonify({"valid": True, "supported": bool(site), "site": site, "error": None})


# ── CV parsing ─────────────────────────────────────────────────────────────────
@app.route("/api/parse-cv", methods=["POST"])
def parse_cv():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    file = request.files["file"]
    if not file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files supported"}), 400
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        file.save(tmp.name)
        try:
            cv_data = parse_cv_pdf(tmp.name)
        except Exception as e:
            return jsonify({"error": f"Failed to parse PDF: {e}"}), 422
        finally:
            try: os.unlink(tmp.name)
            except: pass
    return jsonify(cv_data)


# ── Job matching ───────────────────────────────────────────────────────────────
@app.route("/api/match", methods=["POST"])
def match():
    data    = request.json or {}
    url     = data.get("url", "").strip()
    cv_data = data.get("cv_data", {})
    if not url:     return jsonify({"error": "URL is required"}), 400
    if not cv_data: return jsonify({"error": "CV data is required"}), 400
    scraper = get_scraper(url)
    if not scraper: return jsonify({"error": "No scraper for this site"}), 400
    try:
        jobs   = scraper.fetch_jobs(url)
        top    = match_jobs(cv_data, jobs)   # returns geo-filtered top-5
        return jsonify({
            "jobs":          top,
            "total_scanned": len(jobs),
            "scoring_mode":  top[0].get("mode", "heuristic") if top else "heuristic",
        })
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500


# ── Per-job feedback ───────────────────────────────────────────────────────────
@app.route("/api/job-feedback", methods=["POST"])
def job_feedback():
    data         = request.json or {}
    label        = data.get("label")
    raw_features = data.get("raw_features", [])
    meta         = data.get("meta", {})
    if label not in (0, 1):
        return jsonify({"error": "label must be 0 or 1"}), 400
    if raw_features:
        try:
            from ml.model.classifier import train
            result = train(raw_features, label, meta)
            return jsonify({"status": "ok", "training": result})
        except Exception as e:
            return jsonify({"status": "saved_no_train", "error": str(e)})
    return jsonify({"status": "acknowledged"})


# ── Debug ──────────────────────────────────────────────────────────────────────
@app.route("/api/debug/amazon", methods=["GET"])
def debug_amazon():
    import requests as req_lib
    from scrapers.amazon_jobs import _parse_url, BASE_SEARCH_URL, HEADERS
    url = request.args.get("url", "").strip()
    if not url: return jsonify({"error": "Pass ?url="}), 400
    params = _parse_url(url); params["offset"] = 0; params["result_limit"] = 5
    try:
        resp = req_lib.get(BASE_SEARCH_URL, params=params, headers=HEADERS, timeout=20)
        result = {"status_code": resp.status_code, "final_url": resp.url,
                  "raw_preview": resp.text[:3000]}
        if resp.ok:
            try:
                js = resp.json(); jobs = js.get("jobs", [])
                result.update({"response_keys": list(js.keys()), "jobs_count": len(jobs)})
                if jobs: result["first_job_keys"] = list(jobs[0].keys())
            except: pass
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=8080, host="127.0.0.1")
