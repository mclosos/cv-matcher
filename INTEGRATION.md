# Integration notes

This patch set adds:

1. **Greenhouse scraper** — new file `scrapers/greenhouse.py`
2. **Regions** + **shared location filter** — new files
   `scrapers/regions.py` and `scrapers/_filter.py`
3. **Updated registry** — `scrapers/registry.py` now contains the
   transparent filter wrapper and Greenhouse patterns; hh.ru is gone.
4. **Multi-task scheduler** — `scheduler/models.py`, `scheduler/runner.py`
   and `scheduler/api.py` replace the single-task variants. `MAX_TASKS = 10`.
5. **New UI** — `frontend/templates/scheduled.html`, `scheduled.js`, `scheduled.css`.
6. **Tests** — `tests/test_{regions,filter,greenhouse,registry,scheduler_models}.py`
7. **CI** — `.github/workflows/tests.yml`

## Steps to wire it up in your repo

### A. Drop in the new files
Just copy everything from this patch set on top of the existing tree.
Existing scrapers (amazon, apple, wttj) **don't need any edits** — the
registry's filter wrapper applies the location filter post-fetch when
the scraper doesn't support it natively.

### B. Update `backend/app.py`
Change the scheduler import from the old `scheduler.routes` blueprint
to the new `scheduler.api` blueprint:

```diff
- from scheduler.routes import sched_bp
+ from scheduler.api    import sched_bp
```

And replace the startup restore call. Old:

```python
try:
    from scheduler.engine import restore_task_on_startup
    restore_task_on_startup()
except Exception as e:
    logging.getLogger(__name__).warning(f"Could not restore scheduler: {e}")
```

New:

```python
try:
    from scheduler.runner import schedule_all_from_db
    schedule_all_from_db()
except Exception as e:
    logging.getLogger(__name__).warning(f"Could not restore scheduler: {e}")
```

### C. Update `run.py`
Same change — replace the restore-on-startup call:

```diff
- from scheduler.engine import restore_task_on_startup
- restore_task_on_startup()
+ from scheduler.runner import schedule_all_from_db
+ schedule_all_from_db()
```

### D. Optional cleanup
You can now delete:

- `scheduler/engine.py`        (replaced by `scheduler/models.py` + `runner.py`)
- `scheduler/routes.py`        (replaced by `scheduler/api.py`)
- `scheduler/templates/`       (replaced by `frontend/templates/scheduled.html`)
- `scheduler/static/`          (replaced by `frontend/static/{css,js}/scheduled.*`)
- `scrapers/hh_ru.py`          (no longer registered)
- `scrapers/linkedin.py`       (still referenced in README — drop if you don't want it)

### E. Database migration
The new `scheduler/models.py` automatically detects the legacy
`tasks(id INTEGER PRIMARY KEY)` row and re-keys it with a fresh UUID
on first import. No manual migration is needed; existing scheduled
tasks survive.

### F. Telegram module
`scheduler/telegram.py` is reused unchanged; the runner imports
`send_jobs_sync(token, chat_id, jobs, label)` and `ping_sync(token,
chat_id)`. If your `telegram.py` uses different function names, adjust
the imports in `scheduler/runner.py` and `scheduler/api.py`.

## Verifying

```bash
pip install -r requirements.txt
pytest tests/ -v
python run.py
```

- Open http://localhost:8080/scheduler/ and create a test task with
  `https://job-boards.eu.greenhouse.io/moia` plus a `DACH` location filter.
- Click **Run now** to test the pipeline end-to-end.
