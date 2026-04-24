"""
scheduler/api.py
══════════════════════════════════════════════════════════════════
Flask Blueprint: /scheduler/*

UI
  GET    /scheduler/                   → list/wizard page (scheduled.html)

Tasks (multi-task; up to MAX_TASKS = 10)
  GET    /scheduler/tasks              → list all tasks
  POST   /scheduler/tasks              → create a new task (multipart)
  GET    /scheduler/tasks/<id>         → get one task
  PUT    /scheduler/tasks/<id>         → update a task (multipart or JSON)
  DELETE /scheduler/tasks/<id>         → delete a task
  POST   /scheduler/tasks/<id>/run-now → fire one task immediately
  GET    /scheduler/tasks/<id>/results → last run results

Locations
  GET    /scheduler/locations/search?q=DA   → autocomplete (regions+countries)
  GET    /scheduler/locations/regions       → all known regions
  GET    /scheduler/locations/countries     → all known countries

Validation
  POST   /scheduler/validate/urls           → check user-supplied URLs
  POST   /scheduler/validate/telegram       → ping the bot
"""

from __future__ import annotations
import os
import sys
import json
import logging
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Blueprint, request, jsonify, render_template

log = logging.getLogger(__name__)

_HERE         = Path(__file__).resolve().parent
_TEMPLATE_DIR = _HERE.parent / "frontend" / "templates"

sched_bp = Blueprint(
    "scheduler",
    __name__,
    template_folder = str(_TEMPLATE_DIR),
    url_prefix      = "/scheduler",
)


# ─── UI ────────────────────────────────────────────────────────────────────
@sched_bp.route("/")
@sched_bp.route("/wizard")
def page():
    return render_template("scheduled.html")


# ─── Helpers ───────────────────────────────────────────────────────────────
def _task_safe(task) -> dict:
    """Return task dict with sensitive bits redacted + niceties added."""
    d = asdict(task)
    d.pop("cv_data", None)  # too large; UI fetches separately if needed
    tok = d.get("telegram_token", "")
    d["telegram_token_masked"] = (
        tok[:6] + "…" + tok[-4:] if len(tok) > 10
        else ("set" if tok else "")
    )
    d["telegram_configured"] = bool(d.get("telegram_token") and d.get("telegram_chat_id"))

    # Add live next-run time
    from scheduler.runner import next_run_time
    d["next_run"] = next_run_time(task.id)
    return d


def _parse_str_list(raw: str | None) -> list[str]:
    """Parse a JSON array or comma-separated list of strings."""
    if not raw:
        return []
    raw = raw.strip()
    try:
        v = json.loads(raw)
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
    except Exception:
        pass
    # fallback: comma-separated
    return [p.strip() for p in raw.split(",") if p.strip()]


def _save_uploaded_cv(task_id: str):
    """Returns (cv_data, cv_path) or (None, "") if no file."""
    if "file" not in request.files:
        return None, ""
    file = request.files["file"]
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        return None, ""

    upload_dir = Path("/tmp/cv_uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    cv_path = str(upload_dir / f"task_{task_id}.pdf")
    file.save(cv_path)

    try:
        from backend.cv_parser import parse_cv_pdf
        return parse_cv_pdf(cv_path), cv_path
    except Exception as e:
        log.error(f"CV parse failed: {e}")
        return None, ""


# ─── Task CRUD ─────────────────────────────────────────────────────────────
@sched_bp.route("/tasks", methods=["GET"])
def get_tasks():
    from scheduler.models import list_tasks, MAX_TASKS, task_count
    tasks = list_tasks()
    return jsonify({
        "tasks":     [_task_safe(t) for t in tasks],
        "count":     len(tasks),
        "max_tasks": MAX_TASKS,
        "can_add":   task_count() < MAX_TASKS,
    })


@sched_bp.route("/tasks", methods=["POST"])
def create_task():
    from scheduler.models import ScheduledTask, save_task, MAX_TASKS, task_count
    from scheduler.runner import schedule_task

    if task_count() >= MAX_TASKS:
        return jsonify({"error": f"Max {MAX_TASKS} tasks reached"}), 409

    # Build a fresh task with form values
    task = ScheduledTask()

    cv_data, cv_path = _save_uploaded_cv(task.id)
    if not cv_data:
        return jsonify({"error": "Resume PDF is required"}), 400
    task.cv_data = cv_data
    task.cv_path = cv_path

    task.urls = _parse_str_list(request.form.get("urls", "[]"))
    if not task.urls:
        return jsonify({"error": "At least one URL is required"}), 400

    task.name             = request.form.get("name", "").strip()
    try:
        task.cron_hour    = int(request.form.get("cron_hour", 9))
        task.cron_minute  = int(request.form.get("cron_minute", 0))
    except ValueError:
        return jsonify({"error": "cron_hour/cron_minute must be integers"}), 400
    task.cron_weekdays    = request.form.get("cron_weekdays", "mon-fri").strip() or "mon-fri"
    task.location_filter  = _parse_str_list(request.form.get("location_filter", "[]"))
    task.telegram_token   = request.form.get("telegram_token", "").strip()
    task.telegram_chat_id = request.form.get("telegram_chat_id", "").strip()

    try:
        save_task(task)
    except ValueError as e:
        return jsonify({"error": str(e)}), 409

    schedule_task(task)
    return jsonify({"task": _task_safe(task)}), 201


@sched_bp.route("/tasks/<task_id>", methods=["GET"])
def get_one(task_id):
    from scheduler.models import get_task
    task = get_task(task_id)
    if not task:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"task": _task_safe(task)})


@sched_bp.route("/tasks/<task_id>", methods=["PUT"])
def update_one(task_id):
    from scheduler.models import get_task, save_task
    from scheduler.runner import schedule_task
    task = get_task(task_id)
    if not task:
        return jsonify({"error": "Not found"}), 404

    # Accept either multipart (with optional new CV file) or JSON
    if request.content_type and request.content_type.startswith("multipart/"):
        f = request.form

        # If a new CV was uploaded, replace
        cv_data, cv_path = _save_uploaded_cv(task.id)
        if cv_data:
            task.cv_data = cv_data
            task.cv_path = cv_path

        if "name" in f:             task.name             = f.get("name", "").strip()
        if "urls" in f:             task.urls             = _parse_str_list(f.get("urls"))
        if "cron_hour" in f:
            try: task.cron_hour     = int(f.get("cron_hour"))
            except (TypeError, ValueError):
                return jsonify({"error": "cron_hour must be int"}), 400
        if "cron_minute" in f:
            try: task.cron_minute   = int(f.get("cron_minute"))
            except (TypeError, ValueError):
                return jsonify({"error": "cron_minute must be int"}), 400
        if "cron_weekdays" in f:    task.cron_weekdays    = f.get("cron_weekdays") or "mon-fri"
        if "location_filter" in f:  task.location_filter  = _parse_str_list(f.get("location_filter"))
        if "telegram_token" in f:   task.telegram_token   = f.get("telegram_token", "").strip()
        if "telegram_chat_id" in f: task.telegram_chat_id = f.get("telegram_chat_id", "").strip()
        if "enabled" in f:          task.enabled          = (f.get("enabled") in ("1","true","True","yes"))

    else:
        body = request.get_json(silent=True) or {}
        for key in ("name", "cron_weekdays", "telegram_token",
                    "telegram_chat_id", "status"):
            if key in body:
                setattr(task, key, body[key])
        for key in ("cron_hour", "cron_minute"):
            if key in body:
                try: setattr(task, key, int(body[key]))
                except (TypeError, ValueError):
                    return jsonify({"error": f"{key} must be int"}), 400
        if "urls" in body and isinstance(body["urls"], list):
            task.urls = [str(x) for x in body["urls"]]
        if "location_filter" in body and isinstance(body["location_filter"], list):
            task.location_filter = [str(x) for x in body["location_filter"]]
        if "enabled" in body:
            task.enabled = bool(body["enabled"])

    save_task(task)
    schedule_task(task)
    return jsonify({"task": _task_safe(task)})


@sched_bp.route("/tasks/<task_id>", methods=["DELETE"])
def delete_one(task_id):
    from scheduler.models import delete_task as db_delete
    from scheduler.runner import unschedule_task
    unschedule_task(task_id)
    ok = db_delete(task_id)
    if not ok:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"status": "deleted"})


@sched_bp.route("/tasks/<task_id>/run-now", methods=["POST"])
def run_now(task_id):
    from scheduler.runner import run_now as runner_run_now
    if not runner_run_now(task_id):
        return jsonify({"error": "Not found"}), 404
    return jsonify({"status": "triggered"})


@sched_bp.route("/tasks/<task_id>/results", methods=["GET"])
def task_results(task_id):
    from scheduler.models import get_task
    task = get_task(task_id)
    if not task:
        return jsonify({"error": "Not found"}), 404
    return jsonify({
        "task_id":     task_id,
        "last_run_at": task.last_run_at,
        "results":     task.last_results,
    })


# ─── Locations (regions / countries) ───────────────────────────────────────
@sched_bp.route("/locations/search", methods=["GET"])
def locations_search():
    from scrapers.regions import search_locations
    q = request.args.get("q", "")
    limit = int(request.args.get("limit", 20))
    return jsonify({"results": search_locations(q, limit=limit)})


@sched_bp.route("/locations/regions", methods=["GET"])
def locations_regions():
    from scrapers.regions import all_regions
    return jsonify({"regions": all_regions()})


@sched_bp.route("/locations/countries", methods=["GET"])
def locations_countries():
    from scrapers.regions import all_countries
    return jsonify({"countries": all_countries()})


# ─── Validation helpers (URLs + Telegram) ──────────────────────────────────
@sched_bp.route("/validate/urls", methods=["POST"])
def validate_urls():
    """Fast URL validation — checks against the registry (no scrape)."""
    from scrapers.registry import detect_site
    body = request.get_json(silent=True) or {}
    urls = body.get("urls") or []
    out  = []
    for u in urls:
        u = (u or "").strip()
        site = detect_site(u) if u else None
        out.append({
            "url":       u,
            "valid":     bool(u and (u.startswith("http://") or u.startswith("https://"))),
            "supported": bool(site),
            "site":      site,
        })
    return jsonify({"results": out})


@sched_bp.route("/validate/telegram", methods=["POST"])
def validate_telegram():
    body = request.get_json(silent=True) or {}
    token   = (body.get("telegram_token") or "").strip()
    chat_id = (body.get("telegram_chat_id") or "").strip()
    if not (token and chat_id):
        return jsonify({"ok": False, "error": "token and chat_id required"}), 400
    try:
        from scheduler.telegram import ping_sync
        ok, msg = ping_sync(token, chat_id)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    return jsonify({"ok": ok, "message": msg})
