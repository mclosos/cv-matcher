"""
scheduler/api.py
══════════════════════════════════════════════════════════════════
Flask Blueprint: /scheduler/*

GET  /scheduler/              → wizard UI page
GET  /scheduler/task          → get current task (or null)
POST /scheduler/task          → create/update task (step 1 data)
DELETE /scheduler/task        → delete task + stop job
POST /scheduler/task/run-now  → trigger manual run
POST /scheduler/validate/urls → validate list of URLs
POST /scheduler/validate/telegram → validate telegram bot+chat
GET  /scheduler/last-results  → last scrape results
POST /scheduler/job-feedback  → match/unmatch on scheduled results
GET  /scheduler/next-run      → next scheduled run time
"""

import os
import sys
import json
import tempfile
import logging
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path
from flask import Blueprint, request, jsonify, render_template, send_from_directory

log = logging.getLogger(__name__)

_HERE         = Path(__file__).resolve().parent
_TEMPLATE_DIR = _HERE.parent / "frontend" / "templates"
_STATIC_DIR   = _HERE.parent / "frontend" / "static"

sched_bp = Blueprint(
    "scheduler",
    __name__,
    template_folder = str(_TEMPLATE_DIR),
    url_prefix      = "/scheduler",
)


# ── UI ────────────────────────────────────────────────────────────────────────

@sched_bp.route("/")
@sched_bp.route("/wizard")
def wizard():
    return render_template("scheduled.html")


# ── Task CRUD ─────────────────────────────────────────────────────────────────

@sched_bp.route("/task", methods=["GET"])
def get_task():
    from scheduler.models import load_task
    from scheduler.runner import next_run_time
    task = load_task()
    if not task:
        return jsonify(None)
    d = _task_safe(task)
    d["next_run"] = next_run_time()
    return jsonify(d)


@sched_bp.route("/task", methods=["POST"])
def create_task():
    """
    Accepts multipart/form-data (because we have a file upload).
    Fields:
      file       — PDF resume
      urls       — JSON array string: ["https://...","https://..."]
      cron_hour  — int
      cron_minute— int
      cron_weekdays — string "mon-fri" | "mon,wed,fri" | "mon-sun"
      telegram_token — string (optional at step 1)
      telegram_chat_id — string (optional at step 1)
    """
    from scheduler.models import ScheduledTask, save_task
    from scheduler.runner import schedule_task
    from backend.cv_parser import parse_cv_pdf

    # ── Parse URLs ────────────────────────────────────────────────────────────
    urls_raw = request.form.get("urls", "[]")
    try:
        urls = json.loads(urls_raw)
        if not isinstance(urls, list):
            raise ValueError
    except Exception:
        return jsonify({"error": "urls must be a JSON array"}), 400

    # ── Parse CV file ─────────────────────────────────────────────────────────
    cv_data = {}
    cv_path = ""

    if "file" in request.files:
        file = request.files["file"]
        if not file.filename.lower().endswith(".pdf"):
            return jsonify({"error": "Only PDF files supported"}), 400

        # Save to persistent location
        upload_dir = Path("/tmp/cv_uploads")
        upload_dir.mkdir(parents=True, exist_ok=True)
        cv_path = str(upload_dir / "scheduled_cv.pdf")
        file.save(cv_path)

        try:
            cv_data = parse_cv_pdf(cv_path)
        except Exception as e:
            return jsonify({"error": f"CV parse failed: {e}"}), 422
    else:
        # Try to load existing saved CV
        existing = load_existing_cv()
        if existing:
            cv_data, cv_path = existing
        else:
            return jsonify({"error": "Resume PDF is required"}), 400

    # ── Cron schedule ─────────────────────────────────────────────────────────
    try:
        cron_hour    = int(request.form.get("cron_hour", 9))
        cron_minute  = int(request.form.get("cron_minute", 0))
        cron_weekdays= request.form.get("cron_weekdays", "mon-fri")
    except ValueError:
        return jsonify({"error": "Invalid cron values"}), 400

    # ── Telegram (optional at creation) ───────────────────────────────────────
    tg_token   = request.form.get("telegram_token", "").strip()
    tg_chat_id = request.form.get("telegram_chat_id", "").strip()

    task = ScheduledTask(
        urls          = urls,
        cv_path       = cv_path,
        cv_data       = cv_data,
        cron_hour     = cron_hour,
        cron_minute   = cron_minute,
        cron_weekdays = cron_weekdays,
        telegram_token= tg_token,
        telegram_chat_id = tg_chat_id,
        enabled       = True,
    )
    save_task(task)
    schedule_task(task)

    from scheduler.runner import next_run_time
    return jsonify({
        "status":   "created",
        "task":     _task_safe(task),
        "next_run": next_run_time(),
    })


@sched_bp.route("/task", methods=["DELETE"])
def delete_task():
    from scheduler.models import delete_task as db_delete
    from scheduler.runner import unschedule_task
    unschedule_task()
    db_delete()
    return jsonify({"status": "deleted"})


@sched_bp.route("/task/run-now", methods=["POST"])
def run_now():
    from scheduler.models import load_task
    task = load_task()
    if not task:
        return jsonify({"error": "No task configured"}), 404
    import threading
    threading.Thread(target=__import__("scheduler.runner", fromlist=["run_now"]).run_now, daemon=True).start()
    return jsonify({"status": "triggered"})


@sched_bp.route("/task/telegram", methods=["PATCH"])
def update_telegram():
    """Update telegram config on existing task (step 3 of wizard)."""
    from scheduler.models import load_task, save_task
    task = load_task()
    if not task:
        return jsonify({"error": "No task configured — complete step 1 first"}), 404

    data = request.json or {}
    task.telegram_token   = data.get("telegram_token", task.telegram_token)
    task.telegram_chat_id = data.get("telegram_chat_id", task.telegram_chat_id)
    save_task(task)
    return jsonify({"status": "updated"})


# ── Validation endpoints ──────────────────────────────────────────────────────

@sched_bp.route("/validate/urls", methods=["POST"])
def validate_urls():
    """
    Validate each URL and do a quick sample scrape (first page only).
    Returns per-URL result with sample jobs for the step-2 preview.
    """
    from scrapers.registry import detect_site, get_scraper
    from backend.matcher import match_jobs

    data = request.json or {}
    urls     = data.get("urls", [])
    cv_data  = data.get("cv_data", {})
    results  = []

    for url in urls:
        url = url.strip()
        site = detect_site(url)
        if not site:
            results.append({
                "url": url, "supported": False,
                "error": "Site not supported", "jobs": []
            })
            continue

        try:
            scraper = get_scraper(url)
            # Only fetch first page for preview (max_pages=1)
            jobs = scraper.fetch_jobs(url, max_pages=1)
            if cv_data:
                ranked = match_jobs(cv_data, jobs)[:5]
            else:
                ranked = jobs[:5]
            results.append({
                "url": url, "supported": True, "site": site,
                "total": len(jobs), "jobs": ranked, "error": None
            })
        except Exception as e:
            results.append({
                "url": url, "supported": True, "site": site,
                "error": str(e), "jobs": []
            })

    return jsonify({"results": results})


@sched_bp.route("/validate/telegram", methods=["POST"])
def validate_telegram():
    from scheduler.telegram import validate_bot_sync
    data     = request.json or {}
    token    = data.get("token", "").strip()
    chat_id  = data.get("chat_id", "").strip()
    ok, msg  = validate_bot_sync(token, chat_id)
    return jsonify({"ok": ok, "message": msg})


# ── Results ───────────────────────────────────────────────────────────────────

@sched_bp.route("/last-results", methods=["GET"])
def last_results():
    from scheduler.models import load_task
    from scheduler.runner import next_run_time
    task = load_task()
    if not task:
        return jsonify({"task": None, "results": [], "next_run": None})
    return jsonify({
        "task":      _task_safe(task),
        "results":   task.last_results or [],
        "next_run":  next_run_time(),
        "last_run_at": task.last_run_at,
    })


@sched_bp.route("/job-feedback", methods=["POST"])
def job_feedback():
    """Match/Unmatch on last-results — trains ML model."""
    data        = request.json or {}
    label       = data.get("label")
    raw_features= data.get("raw_features", [])
    meta        = data.get("meta", {})

    if label not in (0, 1):
        return jsonify({"error": "label must be 0 or 1"}), 400

    if raw_features:
        try:
            from ml.model.classifier import train
            result = train(raw_features, label, meta)
            return jsonify({"status": "ok", "training": result})
        except Exception as e:
            return jsonify({"status": "error", "error": str(e)}), 500

    return jsonify({"status": "acknowledged"})


@sched_bp.route("/next-run", methods=["GET"])
def next_run():
    from scheduler.runner import next_run_time
    return jsonify({"next_run": next_run_time()})


# ── Helpers ───────────────────────────────────────────────────────────────────

def _task_safe(task) -> dict:
    """Return task dict with sensitive fields masked."""
    from dataclasses import asdict
    d = asdict(task)
    # Don't expose full CV data in API (it's large)
    d.pop("cv_data", None)
    # Mask token
    tok = d.get("telegram_token", "")
    d["telegram_token_masked"] = (tok[:6] + "…" + tok[-4:]) if len(tok) > 10 else ("set" if tok else "")
    d["telegram_configured"] = bool(d.get("telegram_token") and d.get("telegram_chat_id"))
    return d


def load_existing_cv():
    """Load previously uploaded CV if it still exists."""
    from backend.cv_parser import parse_cv_pdf
    cv_path = "/tmp/cv_uploads/scheduled_cv.pdf"
    if not Path(cv_path).exists():
        return None
    try:
        return parse_cv_pdf(cv_path), cv_path
    except Exception:
        return None
