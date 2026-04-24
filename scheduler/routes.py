"""
scheduler/routes.py — Flask Blueprint for Scheduled Search
Prefix:  /schedule
UI:      GET  /schedule/
API:     all routes under /schedule/api/...
Static:  /schedule/static/<file>
"""
import os, sys, tempfile, json, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path
from flask import Blueprint, request, jsonify, render_template, send_from_directory

_HERE   = Path(__file__).resolve().parent
_TMPL   = _HERE / "templates"
_STATIC = _HERE / "static"

sched_bp = Blueprint(
    "schedule",
    __name__,
    template_folder=str(_TMPL),
    url_prefix="/schedule",
)

# ── Static ──────────────────────────────────────────────────────────────────
@sched_bp.route("/static/<path:filename>")
def sched_static(filename):
    return send_from_directory(str(_STATIC), filename)

# ── UI ───────────────────────────────────────────────────────────────────────
@sched_bp.route("/")
@sched_bp.route("")
def schedule_page():
    return render_template("schedule.html")

# ── Helper import ─────────────────────────────────────────────────────────────
def _engine():
    from scheduler import engine
    return engine

# ── GET /schedule/api/task ────────────────────────────────────────────────────
@sched_bp.route("/api/task", methods=["GET"])
def get_task():
    e = _engine()
    task = e.load_task()
    if task:
        t = {k: v for k, v in task.items() if k != "cv_data"}
        return jsonify({"task": t, "has_cv": e.CV_STORE.exists()})
    return jsonify({"task": None, "has_cv": False})

# ── POST /schedule/api/task (create) ──────────────────────────────────────────
@sched_bp.route("/api/task", methods=["POST"])
def create_task():
    e = _engine()
    if "file" not in request.files:
        return jsonify({"error": "CV file required"}), 400
    file = request.files["file"]
    if not file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF supported"}), 400
    try:
        urls = json.loads(request.form.get("urls", "[]"))
    except Exception:
        return jsonify({"error": "urls must be a JSON array"}), 400
    if not urls:
        return jsonify({"error": "At least one URL required"}), 400

    hour   = int(request.form.get("hour", 9))
    minute = int(request.form.get("minute", 0))

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        file.save(tmp.name)
        try:
            from backend.cv_parser import parse_cv_pdf
            cv_data = parse_cv_pdf(tmp.name)
        except Exception as ex:
            os.unlink(tmp.name)
            return jsonify({"error": f"CV parse failed: {ex}"}), 422
        shutil.copy(tmp.name, str(e.CV_STORE))
        os.unlink(tmp.name)

    import datetime
    task = {
        "urls":             urls,
        "hour":             hour,
        "minute":           minute,
        "active":           False,
        "created_at":       datetime.datetime.utcnow().isoformat(),
        "cv_data":          cv_data,
        "telegram_token":   "",
        "telegram_chat_id": "",
        "last_ran_at":      None,
    }
    e.save_task(task)
    return jsonify({"ok": True, "cv_name": cv_data.get("name", ""), "cv_data": cv_data, "urls": urls})

# ── DELETE /schedule/api/task ─────────────────────────────────────────────────
@sched_bp.route("/api/task", methods=["DELETE"])
def delete_task():
    _engine().delete_task()
    return jsonify({"ok": True})

# ── PATCH /schedule/api/task ──────────────────────────────────────────────────
@sched_bp.route("/api/task", methods=["PATCH"])
def patch_task():
    e = _engine()
    task = e.load_task()
    if not task:
        return jsonify({"error": "No task"}), 404
    data = request.json or {}
    for key in ("hour", "minute", "urls", "telegram_token", "telegram_chat_id"):
        if key in data:
            task[key] = data[key]
    if task.get("active"):
        e.schedule_task(task)
    else:
        e.save_task(task)
    return jsonify({"ok": True})

# ── POST /schedule/api/preview ────────────────────────────────────────────────
@sched_bp.route("/api/preview", methods=["POST"])
def preview():
    data    = request.json or {}
    url     = data.get("url", "").strip()
    cv_data = data.get("cv_data", {})
    if not url or not cv_data:
        return jsonify({"error": "url and cv_data required"}), 400
    try:
        from scrapers.registry import get_scraper
        from backend.matcher import match_jobs
        scraper = get_scraper(url)
        if not scraper:
            return jsonify({"error": "URL not supported"}), 400
        jobs   = scraper.fetch_jobs(url)
        ranked = match_jobs(cv_data, jobs)
        top5   = ranked[:5]
        for j in top5:
            j.pop("_cv_title", None)
            j.pop("_job_title", None)
        return jsonify({"jobs": top5, "total_scanned": len(jobs), "url": url})
    except Exception as ex:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(ex)}), 500

# ── POST /schedule/api/telegram/validate ──────────────────────────────────────
@sched_bp.route("/api/telegram/validate", methods=["POST"])
def telegram_validate():
    e       = _engine()
    data    = request.json or {}
    token   = data.get("token", "").strip()
    chat_id = data.get("chat_id", "").strip()
    if not token or not chat_id:
        return jsonify({"error": "token and chat_id required"}), 400
    result = e.validate_telegram(token, chat_id)
    if result["ok"]:
        task = e.load_task()
        if task:
            task["telegram_token"]   = token
            task["telegram_chat_id"] = chat_id
            task["active"]           = True
            e.schedule_task(task)
    return jsonify(result)

# ── POST /schedule/api/run-now ────────────────────────────────────────────────
@sched_bp.route("/api/run-now", methods=["POST"])
def run_now():
    e    = _engine()
    task = e.load_task()
    if not task:
        return jsonify({"error": "No task configured"}), 400
    import threading
    t = threading.Thread(target=e.run_scheduled_search, kwargs={"task": task}, daemon=True)
    t.start()
    return jsonify({"ok": True, "message": "Search started in background"})

# ── GET /schedule/api/results ─────────────────────────────────────────────────
@sched_bp.route("/api/results", methods=["GET"])
def get_results():
    return jsonify(_engine().load_results())

# ── POST /schedule/api/feedback ───────────────────────────────────────────────
@sched_bp.route("/api/feedback", methods=["POST"])
def feedback():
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
            return jsonify({"ok": True, "training": result})
        except Exception as ex:
            return jsonify({"ok": False, "error": str(ex)}), 500
    return jsonify({"ok": True, "note": "No features — acknowledged only"})
