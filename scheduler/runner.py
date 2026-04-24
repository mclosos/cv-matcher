"""
scheduler/runner.py
══════════════════════════════════════════════════════════════════
Multi-task scheduler runtime.

One APScheduler `cron` job per ScheduledTask, identified by
`f"task-{task.id}"`. Each job, when fired, re-loads its task from
storage (so edits made in the UI take effect on the next tick) and
runs the search → score → notify pipeline.

Public API
----------
  schedule_task(task)        — register / replace job for one task
  unschedule_task(task_id)   — remove job for one task
  schedule_all_from_db()     — restore everything on app startup
  run_now(task_id)           — fire one task immediately (background thread)
  next_run_time(task_id)     — ISO timestamp of next fire, or None
"""

from __future__ import annotations
import logging
import threading
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from scheduler.models import (
    ScheduledTask, get_task, list_tasks, update_last_run,
)

log = logging.getLogger(__name__)

# Single global scheduler shared by the whole process.
_SCHED: BackgroundScheduler | None = None


def get_scheduler() -> BackgroundScheduler:
    global _SCHED
    if _SCHED is None:
        _SCHED = BackgroundScheduler(timezone="UTC")
        _SCHED.start()
        log.info("[Scheduler] APScheduler started")
    return _SCHED


def _job_id(task_id: str) -> str:
    return f"task-{task_id}"


# ─── The actual work ───────────────────────────────────────────────────────
def _run_task(task_id: str) -> None:
    """Top-level callable that APScheduler invokes for each tick."""
    task = get_task(task_id)
    if not task or not task.enabled:
        log.info(f"[Runner] Task {task_id} not found or disabled — skipping")
        return

    log.info(f"[Runner] ▶ task={task.id} ({task.name or 'unnamed'}) "
             f"urls={len(task.urls)} filter={task.location_filter}")

    from scrapers.registry import get_scraper

    all_jobs: list[dict] = []
    for url in task.urls:
        try:
            scraper = get_scraper(url)
            if not scraper:
                log.warning(f"[Runner] No scraper for {url}")
                continue
            jobs = scraper.fetch_jobs(
                url, location_filter=task.location_filter or None,
            )
            log.info(f"[Runner] {url} → {len(jobs)} jobs (after location filter)")
            for j in jobs:
                j["_source_url"] = url
            all_jobs.extend(jobs)
        except Exception as e:
            log.error(f"[Runner] Scrape error for {url}: {e}")

    if not all_jobs:
        log.info("[Runner] No jobs found this run")
        _notify(task, [], "CV Match")
        update_last_run(task.id, [])
        return

    # Deduplicate against previous results
    prev_urls = {j.get("url", "") for j in (task.last_results or [])}
    new_jobs  = [j for j in all_jobs if j.get("url", "") not in prev_urls]
    log.info(f"[Runner] {len(new_jobs)} new jobs (of {len(all_jobs)} total)")

    # Score and rank
    try:
        from backend.matcher import match_jobs
        ranked = match_jobs(task.cv_data, new_jobs)
    except Exception as e:
        log.error(f"[Runner] Scoring error: {e}")
        ranked = [{"score": 0, **j} for j in new_jobs]

    top5 = ranked[:5]
    update_last_run(task.id, top5)
    _notify(task, top5, f"CV Match · {task.name or task.id}")
    log.info(f"[Runner] ✓ Done. Top {len(top5)} sent.")


def _notify(task: ScheduledTask, jobs: list, label: str) -> None:
    if not (task.telegram_token and task.telegram_chat_id):
        log.info("[Runner] No Telegram config — skipping notification")
        return
    try:
        # Lazy import — telegram module may be absent in test env
        from scheduler.telegram import send_jobs_sync
        ok, msg = send_jobs_sync(
            task.telegram_token, task.telegram_chat_id, jobs, label,
        )
        log.info(f"[Runner] Telegram: {msg}")
    except Exception as e:
        log.error(f"[Runner] Telegram error: {e}")


# ─── Public API ────────────────────────────────────────────────────────────
def schedule_task(task: ScheduledTask) -> None:
    """Register or replace the APScheduler job for the given task."""
    sched = get_scheduler()
    job_id = _job_id(task.id)

    if sched.get_job(job_id):
        sched.remove_job(job_id)

    if not task.enabled:
        log.info(f"[Scheduler] Task {task.id} disabled — job not scheduled")
        return

    trigger = CronTrigger(
        hour        = task.cron_hour,
        minute      = task.cron_minute,
        day_of_week = task.cron_weekdays or "mon-fri",
        timezone    = "UTC",
    )
    sched.add_job(
        _run_task,
        trigger          = trigger,
        id               = job_id,
        name             = task.name or task.id,
        args             = [task.id],
        replace_existing = True,
        misfire_grace_time = 300,
    )
    log.info(
        f"[Scheduler] Job {job_id} scheduled: "
        f"{task.cron_weekdays} at {task.cron_hour:02d}:{task.cron_minute:02d} UTC"
    )


def unschedule_task(task_id: str) -> None:
    sched = get_scheduler()
    job_id = _job_id(task_id)
    if sched.get_job(job_id):
        sched.remove_job(job_id)
        log.info(f"[Scheduler] Job {job_id} removed")


def schedule_all_from_db() -> int:
    """Restore every enabled task on app startup. Returns count scheduled."""
    n = 0
    for task in list_tasks():
        if task.enabled:
            try:
                schedule_task(task)
                n += 1
            except Exception as e:
                log.error(f"[Scheduler] Failed to restore {task.id}: {e}")
    log.info(f"[Scheduler] Restored {n} task(s) from DB")
    return n


def run_now(task_id: str) -> bool:
    """Trigger a manual run immediately in a background thread."""
    if not get_task(task_id):
        return False
    threading.Thread(target=_run_task, args=(task_id,), daemon=True).start()
    return True


def next_run_time(task_id: str) -> Optional[str]:
    sched = get_scheduler()
    job = sched.get_job(_job_id(task_id))
    if job and job.next_run_time:
        return job.next_run_time.isoformat()
    return None
