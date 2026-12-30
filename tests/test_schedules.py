"""Cron parsing and the scheduler's job list."""
import datetime
import sys
from unittest import mock

import pytest
from apscheduler.schedulers.background import BackgroundScheduler

import app.scheduler as sched
from app.core.cron import cron_trigger


def weekdays_of(expression):
    trigger, t, days = cron_trigger(expression), datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc), set()
    for _ in range(14):
        t = trigger.get_next_fire_time(None, t)
        days.add(t.strftime("%a"))
        t += datetime.timedelta(minutes=1)
    return days


@pytest.mark.parametrize("field, days", [
    ("1-5", "Mon Tue Wed Thu Fri"),
    ("0", "Sun"),
    ("7", "Sun"),
    ("6,0", "Sat Sun"),
    ("sat-sun", "Sat Sun"),
    ("MON-FRI", "Mon Tue Wed Thu Fri"),
    ("1-5/2", "Mon Wed Fri"),
    ("*/2", "Sun Tue Thu Sat"),
    ("*", "Mon Tue Wed Thu Fri Sat Sun"),
])
def test_weekdays_count_from_sunday(field, days):
    assert weekdays_of(f"0 9 * * {field}") == set(days.split())


@pytest.mark.parametrize("expression", ["", None, "not a cron", "0 9 * * 8", "0 9 * * x", "0 99 * * *", "* * * * */0"])
def test_invalid_cron_is_a_value_error(expression):
    with pytest.raises(ValueError):
        cron_trigger(expression)


@pytest.fixture
def sync(monkeypatch):
    scheduler, known = BackgroundScheduler(), {}
    scheduler.start(paused=True)

    def run(*rows):
        rows = [{"name": f"s{r['id']}", "enabled": True, "timezone": "UTC", "graph_id": 1, "payload": {}, **r} for r in rows]
        monkeypatch.setattr(sched, "list_schedules", lambda: rows)
        sched._sync_schedules(scheduler, known)
        return {j.id: str(j.trigger) for j in scheduler.get_jobs()}

    yield run
    scheduler.shutdown(wait=False)


def test_invalid_schedule_does_not_stop_the_others(sync):
    jobs = sync({"id": 1, "cron": "not a cron"}, {"id": 2, "cron": "0 9 * * *", "timezone": "Nowhere/City"},
                {"id": 3, "cron": "0 9 * * *"})
    assert list(jobs) == ["3"]


def test_edited_schedule_replaces_the_job(sync):
    assert "hour='9'" in sync({"id": 1, "cron": "0 9 * * *"})["1"]
    assert "hour='7'" in sync({"id": 1, "cron": "0 7 * * *"})["1"]
    assert sync({"id": 1, "cron": "oops"}) == {}          # the old time must not keep running
    assert "hour='7'" in sync({"id": 1, "cron": "0 7 * * *"})["1"]
    assert sync({"id": 1, "cron": "0 7 * * *", "enabled": False}) == {}


@pytest.mark.parametrize("graph, started", [({"enabled": True, "priority": 5}, 1), ({"enabled": False, "priority": 5}, 0), (None, 0)])
def test_schedule_does_not_start_a_flow_that_is_off(monkeypatch, graph, started):
    calls = []
    monkeypatch.setitem(sys.modules, "app.worker", mock.MagicMock())
    monkeypatch.setattr("app.core.db.get_graph", lambda graph_id: graph)
    monkeypatch.setattr("app.core.dispatch.dispatch_graph", lambda *a, **k: calls.append(a))
    sched._make_job({"id": 1, "graph_id": 3, "payload": {}})()
    assert len(calls) == started
