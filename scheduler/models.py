"""
scheduler/models.py
══════════════════════════════════════════════════════════════════
Persistence for scheduled search tasks. Up to MAX_TASKS independent
tasks may exist at once.

Each task has its own URLs, CV, cron expression, location filter and
optional Telegram credentials.

Storage: a single SQLite file (no extra deps, works on Pi).
Schema:  tasks(id PK TEXT, data TEXT, updated_at REAL)
"""

from __future__ import annotations
import json
import sqlite3
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

# Hard cap; keep the UI tidy + protect Pi from runaway scheduling.
MAX_TASKS = 10

DB_PATH = Path(__file__).parent.parent / "ml" / "data" / "scheduler.db"


@dataclass
class ScheduledTask:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str = ""
    urls: list = field(default_factory=list)
    cv_path: str = ""
    cv_data: dict = field(default_factory=dict)

    cron_hour:     int = 9
    cron_minute:   int = 0
    cron_weekdays: str = "mon-fri"   # any APScheduler day_of_week expr

    telegram_token:   str = ""
    telegram_chat_id: str = ""

    # Free-text values: country names, alpha-2/3 codes, or region names
    # ("DACH", "France", "remote", …). Empty = no filter.
    location_filter: list = field(default_factory=list)

    created_at:   float = field(default_factory=time.time)
    last_run_at:  float = 0
    last_results: list  = field(default_factory=list)
    enabled:      bool  = True
    status:       str   = "active"   # active | paused | error


# ─── DB plumbing ───────────────────────────────────────────────────────────
def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def _init_db() -> None:
    """Create the tasks table on first run + migrate legacy single-task schema."""
    with _conn() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id          TEXT PRIMARY KEY,
                data        TEXT NOT NULL,
                updated_at  REAL NOT NULL
            )
        """)
        con.commit()

        # Migration: legacy schema had INTEGER PRIMARY KEY (id == 1).
        try:
            row = con.execute(
                "SELECT id, data FROM tasks WHERE id = '1' OR id = 1"
            ).fetchone()
        except sqlite3.OperationalError:
            row = None
        if row:
            try:
                payload = json.loads(row["data"])
                payload["id"] = uuid.uuid4().hex[:12]
                con.execute(
                    "INSERT OR REPLACE INTO tasks (id, data, updated_at) "
                    "VALUES (?, ?, ?)",
                    (payload["id"], json.dumps(payload), time.time()),
                )
                con.execute("DELETE FROM tasks WHERE id IN ('1', 1)")
                con.commit()
            except Exception:
                pass


_init_db()


# ─── CRUD ──────────────────────────────────────────────────────────────────
def list_tasks() -> list[ScheduledTask]:
    """Return all tasks ordered by creation time (oldest first)."""
    with _conn() as con:
        rows = con.execute("SELECT data FROM tasks").fetchall()
    tasks = []
    for r in rows:
        try:
            tasks.append(ScheduledTask(**json.loads(r["data"])))
        except Exception:
            continue
    tasks.sort(key=lambda t: t.created_at)
    return tasks


def task_count() -> int:
    with _conn() as con:
        return con.execute("SELECT COUNT(*) AS c FROM tasks").fetchone()["c"]


def get_task(task_id: str) -> Optional[ScheduledTask]:
    if not task_id:
        return None
    with _conn() as con:
        row = con.execute(
            "SELECT data FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
    if not row:
        return None
    try:
        return ScheduledTask(**json.loads(row["data"]))
    except Exception:
        return None


def save_task(task: ScheduledTask) -> ScheduledTask:
    """
    Insert or update. Raises ValueError if creating a NEW task would
    push us over MAX_TASKS.
    """
    if not get_task(task.id) and task_count() >= MAX_TASKS:
        raise ValueError(
            f"Cannot create more than {MAX_TASKS} scheduled tasks "
            f"(currently {task_count()})."
        )
    with _conn() as con:
        con.execute(
            "INSERT OR REPLACE INTO tasks (id, data, updated_at) VALUES (?,?,?)",
            (task.id, json.dumps(asdict(task)), time.time()),
        )
        con.commit()
    return task


def delete_task(task_id: str) -> bool:
    with _conn() as con:
        cur = con.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        con.commit()
        return cur.rowcount > 0


def update_last_run(task_id: str, results: list) -> None:
    """Convenience: bump last_run_at + replace last_results in-place."""
    task = get_task(task_id)
    if not task:
        return
    task.last_run_at  = time.time()
    task.last_results = results
    save_task(task)


# ─── Backwards-compat ──────────────────────────────────────────────────────
def load_task() -> Optional[ScheduledTask]:
    """Legacy helper — returns the first task if exactly one exists."""
    tasks = list_tasks()
    return tasks[0] if len(tasks) == 1 else None
