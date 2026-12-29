"""Open runs must not be failed or repeated while they are still in progress."""
import types
import unittest.mock as mock

import pytest

import app.worker as worker
from app.core import reconcile


@pytest.fixture
def env(monkeypatch):
    e = types.SimpleNamespace(closed=[], rows=[], states={}, known=set(), waiting=0, checks=0)

    def close(task_id, status, result):
        e.closed.append((task_id, status))
        return True

    class Result:
        def __init__(self, task_id, app=None):
            self.state, self.result = e.states.get(task_id, ("PENDING", None))

    class NowThread:
        def __init__(self, target, args, **kw):
            self.run = lambda: target(*args)

        def start(self):
            e.checks += 1
            self.run()

    monkeypatch.setattr("app.core.db.close_open_run", close)
    monkeypatch.setattr("celery.result.AsyncResult", Result)
    monkeypatch.setattr(reconcile.threading, "Thread", NowThread)
    monkeypatch.setattr(reconcile, "broker_available", lambda: True)
    monkeypatch.setattr(reconcile, "_open_runs", lambda: e.rows)
    monkeypatch.setattr(reconcile, "_tasks_waiting", lambda: e.waiting)
    monkeypatch.setattr(reconcile, "_tasks_known_to_workers", lambda ids: e.known)
    monkeypatch.setattr(reconcile, "_missing", set())
    monkeypatch.setattr(reconcile, "_last_check", float("-inf"))
    monkeypatch.setattr(reconcile, "CHECK_INTERVAL_S", 0)
    for name in ("enqueue_script", "enqueue_graph", "enqueue_workflow"):
        monkeypatch.setattr(getattr(worker, name), "apply_async",
                            mock.Mock(side_effect=AssertionError("must not re-queue")))
    return e


def run(task_id="t", status="running", age=600):
    return {"task_id": task_id, "status": status, "age_seconds": age}


def reconcile_times(n):
    for _ in range(n):
        reconcile.reconcile_runs()


def test_run_in_progress_is_left_alone(env):
    env.rows, env.known = [run()], {"t"}
    reconcile_times(3)
    assert env.closed == [] and env.checks == 3


def test_young_run_is_not_questioned(env):
    env.rows = [run(age=30)]
    reconcile_times(3)
    assert env.closed == [] and env.checks == 0


def test_lost_run_fails_on_the_second_miss(env):
    env.rows = [run()]
    reconcile_times(1)
    assert env.closed == []
    reconcile_times(1)
    assert env.closed == [("t", "failed")]


def test_misses_must_be_consecutive(env):
    env.rows = [run()]
    reconcile_times(1)
    env.known = {"t"}
    reconcile_times(1)
    env.known = set()
    reconcile_times(1)
    assert env.closed == []


def test_waiting_run_is_kept_while_the_broker_holds_tasks(env):
    env.rows, env.waiting = [run(status="queued")], 5
    reconcile_times(3)
    assert env.closed == []
    env.waiting = 0
    reconcile_times(2)
    assert env.closed == [("t", "failed")]


def test_nothing_is_concluded_without_a_worker_reply(env):
    env.rows, env.known = [run()], None
    reconcile_times(3)
    assert env.closed == []


@pytest.mark.parametrize("state,status", [
    (("SUCCESS", {"a": 1}), "succeeded"),
    (("FAILURE", RuntimeError("x")), "failed"),
    (("REVOKED", None), "cancelled"),
])
def test_finished_task_updates_the_run(env, state, status):
    env.rows, env.states = [run(age=10)], {"t": state}
    reconcile_times(1)
    assert env.closed == [("t", status)]


def test_worker_checks_are_throttled(env, monkeypatch):
    monkeypatch.setattr(reconcile, "CHECK_INTERVAL_S", 30)
    env.rows = [run()]
    reconcile_times(5)
    assert env.checks == 1


def test_errors_do_not_reach_the_page(monkeypatch):
    monkeypatch.setattr(reconcile, "_open_runs", mock.Mock(side_effect=RuntimeError("db down")))
    reconcile.reconcile_runs()
