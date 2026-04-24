"""Tests for scheduler/models.py — uses an in-memory DB per test."""
import sys, os, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from pathlib import Path


@pytest.fixture(autouse=True)
def _isolated_db(monkeypatch, tmp_path):
    """Point DB_PATH at a temp file before each test, fresh import."""
    db_path = tmp_path / "scheduler.db"
    # Patch the constant + reload the module-level table
    import scheduler.models as M
    monkeypatch.setattr(M, "DB_PATH", db_path)
    # Re-init schema in the new file
    M._init_db()
    yield
    # tmp_path cleanup is automatic


def _fresh_task(**overrides):
    from scheduler.models import ScheduledTask
    base = {
        "name": "test",
        "urls": ["https://job-boards.eu.greenhouse.io/moia"],
        "cron_hour": 8,
        "cron_minute": 30,
        "cron_weekdays": "mon-fri",
    }
    base.update(overrides)
    return ScheduledTask(**base)


class TestCRUD:
    def test_save_and_get(self):
        from scheduler.models import save_task, get_task
        t = _fresh_task(name="alpha")
        save_task(t)
        loaded = get_task(t.id)
        assert loaded is not None
        assert loaded.name == "alpha"
        assert loaded.urls == ["https://job-boards.eu.greenhouse.io/moia"]

    def test_list_empty(self):
        from scheduler.models import list_tasks
        assert list_tasks() == []

    def test_list_multiple(self):
        from scheduler.models import save_task, list_tasks
        save_task(_fresh_task(name="a"))
        save_task(_fresh_task(name="b"))
        save_task(_fresh_task(name="c"))
        names = [t.name for t in list_tasks()]
        assert sorted(names) == ["a", "b", "c"]

    def test_unique_ids(self):
        from scheduler.models import save_task, list_tasks
        save_task(_fresh_task())
        save_task(_fresh_task())
        ids = [t.id for t in list_tasks()]
        assert len(ids) == 2 and ids[0] != ids[1]

    def test_update_in_place(self):
        from scheduler.models import save_task, get_task
        t = _fresh_task(name="orig")
        save_task(t)
        t.name = "renamed"
        save_task(t)
        loaded = get_task(t.id)
        assert loaded.name == "renamed"

    def test_delete(self):
        from scheduler.models import save_task, delete_task, get_task
        t = _fresh_task()
        save_task(t)
        assert delete_task(t.id) is True
        assert get_task(t.id) is None
        # Deleting again should return False
        assert delete_task(t.id) is False

    def test_get_unknown(self):
        from scheduler.models import get_task
        assert get_task("nope") is None
        assert get_task("") is None


class TestMaxTasks:
    def test_can_create_up_to_max(self):
        from scheduler.models import save_task, MAX_TASKS, task_count
        for _ in range(MAX_TASKS):
            save_task(_fresh_task())
        assert task_count() == MAX_TASKS

    def test_raises_above_max(self):
        from scheduler.models import save_task, MAX_TASKS
        for _ in range(MAX_TASKS):
            save_task(_fresh_task())
        with pytest.raises(ValueError, match="Cannot create more"):
            save_task(_fresh_task())

    def test_update_above_max_still_allowed(self):
        # Updating an existing task must not be blocked by the cap.
        from scheduler.models import save_task, MAX_TASKS
        tasks = [_fresh_task() for _ in range(MAX_TASKS)]
        for t in tasks:
            save_task(t)
        # Modifying one of the existing ones is still allowed
        tasks[0].name = "changed"
        save_task(tasks[0])  # should not raise


class TestUpdateLastRun:
    def test_persists_run_data(self):
        from scheduler.models import save_task, update_last_run, get_task
        t = _fresh_task()
        save_task(t)
        results = [{"title": "A"}, {"title": "B"}]
        update_last_run(t.id, results)
        loaded = get_task(t.id)
        assert loaded.last_results == results
        assert loaded.last_run_at > 0


class TestLocationFilterField:
    def test_persists_filter(self):
        from scheduler.models import save_task, get_task
        t = _fresh_task(location_filter=["DACH", "France"])
        save_task(t)
        loaded = get_task(t.id)
        assert loaded.location_filter == ["DACH", "France"]

    def test_default_empty(self):
        from scheduler.models import save_task, get_task
        t = _fresh_task()
        save_task(t)
        loaded = get_task(t.id)
        assert loaded.location_filter == []
