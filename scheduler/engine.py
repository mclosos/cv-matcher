"""
scheduler/engine.py — Core scheduling engine
"""
from __future__ import annotations
import json, logging, os, time
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

DATA_DIR    = Path(os.environ.get("CV_MATCHER_DATA", "ml/data"))
TASK_FILE   = DATA_DIR / "scheduled_task.json"
RESULT_FILE = DATA_DIR / "last_run_results.json"
CV_STORE    = DATA_DIR / "task_cv.pdf"
DATA_DIR.mkdir(parents=True, exist_ok=True)

_scheduler = None

# ── Task persistence ───────────────────────────────────────────────────────────
def load_task() -> dict | None:
    if not TASK_FILE.exists(): return None
    try: return json.loads(TASK_FILE.read_text())
    except: return None

def save_task(task: dict):
    TASK_FILE.write_text(json.dumps(task, default=str, indent=2))

def delete_task():
    for f in (TASK_FILE, RESULT_FILE):
        if f.exists(): f.unlink()
    _cancel_job()

def load_results() -> dict:
    if not RESULT_FILE.exists():
        return {"jobs": [], "ran_at": None, "total_scanned": 0}
    try: return json.loads(RESULT_FILE.read_text())
    except: return {"jobs": [], "ran_at": None, "total_scanned": 0}

def save_results(results: dict):
    RESULT_FILE.write_text(json.dumps(results, default=str, indent=2))

# ── APScheduler ────────────────────────────────────────────────────────────────
_JOB_ID = "cv_matcher_search"

def _get_scheduler():
    global _scheduler
    if _scheduler is None:
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
            _scheduler = BackgroundScheduler(timezone="UTC")
            _scheduler.start()
            log.info("APScheduler started")
        except ImportError:
            log.warning("apscheduler not installed — install with: pip install apscheduler")
    return _scheduler

def _cancel_job():
    s = _get_scheduler()
    if s:
        try: s.remove_job(_JOB_ID)
        except: pass

def schedule_task(task: dict):
    save_task(task)
    _cancel_job()
    s = _get_scheduler()
    if not s:
        log.warning("Scheduler unavailable — task saved but won't run automatically")
        return
    try:
        from apscheduler.triggers.cron import CronTrigger
        s.add_job(
            run_scheduled_search,
            trigger=CronTrigger(hour=task.get("hour", 9), minute=task.get("minute", 0)),
            id=_JOB_ID,
            replace_existing=True,
            misfire_grace_time=300,
        )
        log.info(f"Scheduled: daily at {task.get('hour',9):02d}:{task.get('minute',0):02d} UTC")
    except Exception as e:
        log.error(f"schedule_task failed: {e}")

def restore_task_on_startup():
    task = load_task()
    if task and task.get("active"):
        log.info("Restoring scheduled task from disk")
        schedule_task(task)

# ── Search execution ───────────────────────────────────────────────────────────
def run_scheduled_search(task: dict | None = None):
    if task is None:
        task = load_task()
    if not task:
        log.warning("No task configured")
        return

    log.info("=== Scheduled search starting ===")
    ran_at = datetime.now(timezone.utc).isoformat()

    cv_data = task.get("cv_data")
    if not cv_data and CV_STORE.exists():
        try:
            from backend.cv_parser import parse_cv_pdf
            cv_data = parse_cv_pdf(str(CV_STORE))
        except Exception as e:
            log.error(f"CV parse failed: {e}"); return

    last    = load_results()
    seen    = {j["url"] for j in last.get("jobs", [])}
    all_jobs= []
    total   = 0

    for url in task.get("urls", []):
        try:
            from scrapers.registry import get_scraper
            scraper = get_scraper(url)
            if not scraper: continue
            jobs = scraper.fetch_jobs(url)
            total += len(jobs)
            new = [j for j in jobs if j.get("url") not in seen]
            log.info(f"{url}: {len(jobs)} total, {len(new)} new")
            all_jobs.extend(new)
        except Exception as e:
            log.error(f"Scrape {url} failed: {e}")

    if not all_jobs:
        log.info("No new jobs")
        results = {"jobs": [], "ran_at": ran_at, "total_scanned": total, "message": "no_new_jobs"}
        save_results(results)
        _send_telegram(task, [], "no_new_jobs")
        return

    from backend.matcher import match_jobs
    ranked = match_jobs(cv_data, all_jobs)
    top5   = ranked[:5]

    results = {"jobs": top5, "ran_at": ran_at, "total_scanned": total,
               "total_new": len(all_jobs), "message": "ok"}
    save_results(results)
    log.info(f"=== Done: {len(all_jobs)} new, top {len(top5)} saved ===")
    _send_telegram(task, top5)

    task["last_ran_at"] = ran_at
    save_task(task)

# ── Telegram ───────────────────────────────────────────────────────────────────
def _esc(s: str) -> str:
    for ch in r"_*[]()~`>#+-=|{}.!":
        s = s.replace(ch, "\\" + ch)
    return s

def _send_telegram(task: dict, jobs: list[dict], msg_type: str = "ok"):
    token   = task.get("telegram_token") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = task.get("telegram_chat_id") or os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id: return

    if msg_type == "no_new_jobs" or not jobs:
        text = "🔍 *CV Matcher*\n\nНичего не найдено — новых подходящих вакансий нет\\."
    else:
        lines = ["🔍 *CV Matcher — Актуальные вакансии:*\n"]
        for i, job in enumerate(jobs, 1):
            title   = _esc(job.get("title", "Untitled"))
            company = _esc(job.get("company", ""))
            score   = job.get("score", 0)
            url     = job.get("url", "")
            line    = f"{i}\\. [{title}]({url})"
            if company: line += f" — {company}"
            line += f" *{score}%*"
            lines.append(line)
        text = "\n".join(lines)

    import requests as req
    try:
        r = req.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text,
                  "parse_mode": "MarkdownV2", "disable_web_page_preview": False},
            timeout=10)
        if r.ok: log.info("Telegram sent ✓")
        else:    log.warning(f"Telegram error: {r.text[:200]}")
    except Exception as e:
        log.error(f"Telegram failed: {e}")

def validate_telegram(token: str, chat_id: str) -> dict:
    import requests as req
    try:
        r = req.get(f"https://api.telegram.org/bot{token}/getMe", timeout=8)
        if not r.ok:
            return {"ok": False, "error": r.json().get("description", r.text[:100])}
        bot_name = r.json()["result"]["username"]
    except Exception as e:
        return {"ok": False, "error": str(e)}

    try:
        r = req.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id,
                  "text": f"✅ CV Matcher подключён\\! Бот @{_esc(bot_name)} готов к работе\\.",
                  "parse_mode": "MarkdownV2"},
            timeout=8)
        if r.ok: return {"ok": True, "bot_name": bot_name}
        return {"ok": False, "error": r.json().get("description", r.text[:200])}
    except Exception as e:
        return {"ok": False, "error": str(e)}
