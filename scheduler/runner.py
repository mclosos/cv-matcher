"""
scheduler/runner.py
══════════════════════════════════════════════════════════════════
APScheduler-based job runner for scheduled CV searches.

The runner:
  1. Loads the active task from DB
  2. Scrapes each URL in the task
  3. Deduplicates against jobs seen in previous runs
  4. Scores + ranks with the ML scorer
  5. Stores top-5 in the task's last_results
  6. Sends Telegram notification
"""

import logging
import time
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

_scheduler = None   # singleton APScheduler instance


def get_scheduler():
    global _scheduler
    if _scheduler is None:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.executors.pool import ThreadPoolExecutor
        _scheduler = BackgroundScheduler(
            executors={"default": ThreadPoolExecutor(2)},
            job_defaults={"misfire_grace_time": 3600},
        )
        _scheduler.start()
        log.info("[Scheduler] APScheduler started")
    return _scheduler


def _run_search():
    """Execute one scheduled search cycle."""
    from scheduler.models import load_task, update_last_run
    from scheduler.telegram import send_jobs_sync

    task = load_task()
    if not task or not task.enabled:
        log.info("[Scheduler] No active task or task disabled — skipping")
        return

    log.info(f"[Scheduler] Running search for {len(task.urls)} URL(s)")
    cv_data = task.cv_data

    all_jobs = []

    # ── Scrape each URL ───────────────────────────────────────────────────────
    for url in task.urls:
        try:
            from scrapers.registry import get_scraper
            scraper = get_scraper(url)
            if not scraper:
                log.warning(f"[Scheduler] No scraper for {url}")
                continue
            jobs = scraper.fetch_jobs(url)
            log.info(f"[Scheduler] {url} → {len(jobs)} jobs")
            for j in jobs:
                j["_source_url"] = url
            all_jobs.extend(jobs)
        except Exception as e:
            log.error(f"[Scheduler] Scrape error for {url}: {e}")

    if not all_jobs:
        log.info("[Scheduler] No jobs found this run")
        _notify(task, [], "CV Match")
        update_last_run([])
        return

    # ── Deduplicate against previous results ──────────────────────────────────
    prev_urls = {j.get("url", "") for j in (task.last_results or [])}
    # Filter to only NEW jobs (not seen before)
    new_jobs = [j for j in all_jobs if j.get("url", "") not in prev_urls]
    log.info(f"[Scheduler] {len(new_jobs)} new jobs (of {len(all_jobs)} total)")

    # ── Score and rank ────────────────────────────────────────────────────────
    try:
        from backend.matcher import match_jobs
        ranked = match_jobs(cv_data, new_jobs)
    except Exception as e:
        log.error(f"[Scheduler] Scoring error: {e}")
        # Fallback: return unscored
        ranked = [{"score": 0, **j} for j in new_jobs]

    top5 = ranked[:5]

    # ── Persist + notify ──────────────────────────────────────────────────────
    update_last_run(top5)
    _notify(task, top5, "CV Match Scheduler")
    log.info(f"[Scheduler] Done. Top {len(top5)} sent.")


def _notify(task, jobs, label):
    if task.telegram_token and task.telegram_chat_id:
        ok, msg = __import__("scheduler.telegram", fromlist=["send_jobs_sync"]).send_jobs_sync(
            task.telegram_token, task.telegram_chat_id, jobs, label
        )
        log.info(f"[Scheduler] Telegram: {msg}")
    else:
        log.info("[Scheduler] No Telegram config — skipping notification")


# ── Public API ────────────────────────────────────────────────────────────────

def schedule_task(task):
    """Register or replace the APScheduler job for the given task."""
    from apscheduler.triggers.cron import CronTrigger

    sched = get_scheduler()

    # Remove any existing job
    if sched.get_job("cv_search"):
        sched.remove_job("cv_search")

    if not task.enabled:
        log.info("[Scheduler] Task disabled — job not scheduled")
        return

    # Parse weekdays: "mon-fri" → cron day_of_week
    dow = task.cron_weekdays or "mon-fri"

    trigger = CronTrigger(
        hour       = task.cron_hour,
        minute     = task.cron_minute,
        day_of_week= dow,
        timezone   = "UTC",
    )

    sched.add_job(
        _run_search,
        trigger = trigger,
        id      = "cv_search",
        name    = "CV Search",
        replace_existing = True,
    )
    log.info(
        f"[Scheduler] Job scheduled: {dow} at {task.cron_hour:02d}:{task.cron_minute:02d} UTC"
    )


def unschedule_task():
    sched = get_scheduler()
    if sched.get_job("cv_search"):
        sched.remove_job("cv_search")
        log.info("[Scheduler] Job removed")


def run_now():
    """Trigger a manual run immediately (for testing)."""
    _run_search()


def next_run_time() -> str | None:
    sched = get_scheduler()
    job = sched.get_job("cv_search")
    if job and job.next_run_time:
        return job.next_run_time.isoformat()
    return None


def restore_from_db():
    """Called on app startup to restore any persisted task."""
    from scheduler.models import load_task
    task = load_task()
    if task and task.enabled:
        schedule_task(task)
        log.info("[Scheduler] Restored task from DB")
