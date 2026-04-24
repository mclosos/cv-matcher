"""
scheduler/models.py
══════════════════════════════════════════════════════════════════
Persistent storage for scheduled search tasks.
Uses SQLite (single-file, no extra deps, works on Raspberry Pi).

Schema: one row = one active task (we support max 1 task at a time).
"""

import json
import sqlite3
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).parent.parent / "ml" / "data" / "scheduler.db"


@dataclass
class ScheduledTask:
    id: int = 1                           # always 1 (single-task mode)
    urls: list = field(default_factory=list)
    cv_path: str = ""                     # path to saved PDF on server
    cv_data: dict = field(default_factory=dict)  # parsed CV JSON
    cron_hour: int = 9                    # hour (0-23 UTC)
    cron_minute: int = 0                  # minute (0-59)
    cron_weekdays: str = "mon-fri"        # cron weekday expression
    telegram_token: str = ""
    telegram_chat_id: str = ""
    created_at: float = field(default_factory=time.time)
    last_run_at: float = 0
    last_results: list = field(default_factory=list)  # last scrape top-5
    enabled: bool = True
    status: str = "active"               # active | paused | error


# ── DB helpers ────────────────────────────────────────────────────────────────

def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def _init_db():
    with _conn() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id          INTEGER PRIMARY KEY,
                data        TEXT NOT NULL,
                updated_at  REAL NOT NULL
            )
        """)
        con.commit()


_init_db()


def save_task(task: ScheduledTask) -> ScheduledTask:
    with _conn() as con:
        con.execute(
            "INSERT OR REPLACE INTO tasks (id, data, updated_at) VALUES (?,?,?)",
            (task.id, json.dumps(asdict(task)), time.time())
        )
        con.commit()
    return task


def load_task() -> Optional[ScheduledTask]:
    with _conn() as con:
        row = con.execute("SELECT data FROM tasks WHERE id=1").fetchone()
    if not row:
        return None
    d = json.loads(row["data"])
    return ScheduledTask(**d)


def delete_task():
    with _conn() as con:
        con.execute("DELETE FROM tasks WHERE id=1")
        con.commit()


def update_last_run(results: list):
    task = load_task()
    if task:
        task.last_run_at = time.time()
        task.last_results = results
        save_task(task)
