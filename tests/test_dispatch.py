"""Starting runs with and without a working broker."""
import itertools
import json
import unittest.mock as mock

import kombu.exceptions
import pytest
import redis

import app.worker as worker
from app.core import dispatch


@pytest.fixture
def events(monkeypatch):
    """Record DB writes and publishes, in order."""
    import app.core.db as db_mod
    log = []
    conn = mock.MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.execute.side_effect = lambda sql, params=None: log.append((sql.split()[0], params))
    monkeypatch.setattr(db_mod, "get_conn", lambda: conn)
    monkeypatch.setattr(worker.enqueue_graph, "apply_async",
                        lambda **kw: log.append(("PUBLISH", kw["task_id"])))
    return log


@pytest.fixture
def task(monkeypatch):
    """Run the real Celery task with its DB, stream and alerts stubbed."""
    stub = mock.MagicMock()
    stub.statuses = []
    stub.run_graph.return_value = {"traces": []}
    monkeypatch.setattr(worker, "update_run", lambda task_id, status, **kw: stub.statuses.append(status))
    monkeypatch.setattr(worker, "get_graph", lambda gid: {"id": gid, "name": "f", "graph_json": "{}"})
    monkeypatch.setattr(worker, "_make_run_publisher", lambda task_id: None)
    monkeypatch.setattr(worker, "_send_run_alert", stub.alert)
    monkeypatch.setattr("app.core.executor.run_graph", stub.run_graph)
    monkeypatch.setattr("app.core.db.init_db", stub.init_db)
    return stub


def test_queued_run_is_recorded_before_it_is_published(events, monkeypatch):
    monkeypatch.setattr(dispatch, "broker_available", lambda: True)
    task_id = dispatch.dispatch_graph(7, {"a": 1}, workspace_id=2)
    # The plan of the workspace, the run, the number of runs in this hour
    assert [e[0] for e in events] == ["SELECT", "INSERT", "INSERT", "PUBLISH"]
    assert events[1][1] == (task_id, 7, None, '{"a": 1}', 2)
    assert events[3][1] == task_id
    assert not dispatch.is_inline(task_id)


def test_runs_inline_when_broker_is_down(events, task, monkeypatch):
    monkeypatch.setattr(dispatch, "broker_available", lambda: False)
    task_id = dispatch.dispatch_graph(7, {"a": 1}, start_node_id="n2", prior_context={"n1": 1}, background=False)
    assert dispatch.is_inline(task_id)
    assert [e[0] for e in events] == ["INSERT"]
    assert task.statuses == ["running", "succeeded"]
    assert task.run_graph.call_args.args[1] == {"a": 1}
    assert task.run_graph.call_args.kwargs["start_node_id"] == "n2"
    task.init_db.assert_not_called()


@pytest.mark.parametrize("error", [
    kombu.exceptions.OperationalError("refused"),
    redis.exceptions.ConnectionError("refused"),
])
def test_runs_inline_when_publishing_fails(events, task, monkeypatch, error):
    monkeypatch.setattr(dispatch, "broker_available", lambda: True)
    monkeypatch.setattr(worker.enqueue_graph, "apply_async", mock.Mock(side_effect=error))
    task_id = dispatch.dispatch_graph(7, {}, background=False)
    (insert, (queued_id, *_)), (update, renamed) = events
    assert (insert, update) == ("INSERT", "UPDATE")
    assert renamed == (task_id, queued_id)
    assert dispatch.is_inline(task_id)
    assert task.statuses == ["running", "succeeded"]


def test_background_run_does_not_block_the_caller(events, monkeypatch):
    submitted = []
    monkeypatch.setattr(dispatch, "broker_available", lambda: False)
    monkeypatch.setattr(dispatch._inline_pool, "submit", lambda fn, *a: submitted.append((fn, a[0])))
    task_id = dispatch.dispatch_graph(7, {})
    assert submitted == [(dispatch._run_inline, task_id)]


@pytest.mark.parametrize("error", [ValueError("bad flow"), OSError("network down")])
def test_inline_failure_is_final_and_sends_one_alert(events, task, monkeypatch, error):
    task.run_graph.side_effect = error
    monkeypatch.setattr(dispatch, "broker_available", lambda: False)
    dispatch.dispatch_graph(7, {}, background=False)
    assert task.statuses == ["running", "failed"]
    assert task.run_graph.call_count == 1
    task.alert.assert_called_once()


def test_crash_outside_the_flow_is_recorded(monkeypatch):
    recorded = []
    monkeypatch.setattr("app.core.db.update_run", lambda task_id, status, **kw: recorded.append(status))
    monkeypatch.setattr(worker, "update_run", mock.Mock(side_effect=RuntimeError("boom")))
    dispatch._run_inline("inline-api-x", [7, {}], {})
    assert recorded == ["failed"]


def test_worker_marks_run_dead_after_last_retry(task):
    task.run_graph.side_effect = OSError("network down")
    worker.enqueue_graph.push_request(id="t", retries=worker._MAX_RETRIES, is_eager=False)
    try:
        worker.enqueue_graph.run(7, {})
    finally:
        worker.enqueue_graph.pop_request()
    assert task.statuses == ["running", "dead"]
    task.alert.assert_called_once()


def test_broker_check(monkeypatch):
    client = mock.MagicMock()
    monkeypatch.setattr(dispatch.redis, "from_url", lambda url, **kw: client)
    monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
    monkeypatch.setenv("REDIS_URL", "redis://x:6379/0")
    assert dispatch.broker_available()
    client.ping.side_effect = redis.exceptions.TimeoutError("slow")
    assert not dispatch.broker_available()
    monkeypatch.setenv("CELERY_BROKER_URL", "amqp://x")
    assert dispatch.broker_available()


def test_run_publisher_is_none_without_redis(monkeypatch):
    client = mock.MagicMock()
    client.delete.side_effect = redis.exceptions.ConnectionError("refused")
    monkeypatch.setattr("redis.from_url", lambda *a, **kw: client)
    assert worker._make_run_publisher("t") is None


def test_live_feed_polls_the_database_when_redis_goes_away(monkeypatch):
    from app.routers import runs
    client = mock.MagicMock()
    client.xread.side_effect = redis.exceptions.ConnectionError("gone")
    monkeypatch.setattr("redis.from_url", lambda *a, **kw: client)
    clock = itertools.count()
    monkeypatch.setattr(runs, "_time", mock.Mock(time=lambda: next(clock)))
    monkeypatch.setattr(runs, "_check_admin", lambda request: {"role": "owner"})
    monkeypatch.setattr(runs, "_resolve_workspace", lambda request, user: 1)
    monkeypatch.setattr(runs, "get_run_by_task", mock.Mock(side_effect=[
        {"status": "running", "graph_id": 1, "workspace_id": 1}, {"status": "succeeded", "traces": [{"node_id": "a"}], "result": {}}]))
    monkeypatch.setattr(runs, "StreamingResponse", lambda gen, **kw: list(gen))
    events = [json.loads(e.removeprefix("data: ")) for e in runs.api_stream_run("t", None)]
    assert [e["type"] for e in events] == ["node_done", "run_done"]


def test_status_pages_report_an_outage(monkeypatch):
    from app.routers import admin, runs
    down = redis.exceptions.ConnectionError("refused")
    monkeypatch.setattr("redis.from_url", mock.Mock(side_effect=down))
    monkeypatch.setattr(worker.app.control, "ping", mock.Mock(side_effect=down))
    monkeypatch.setattr(worker.app.control, "inspect", mock.Mock(side_effect=down))
    monkeypatch.setattr(runs, "_check_admin", lambda request: {})
    monkeypatch.setattr(admin, "_check_admin", lambda request: {"role": "owner"})
    assert runs.api_run_queue(None)["ok"] is False
    status = admin.api_system_status(None)
    assert status["redis"]["status"] == "error"
    assert status["worker"]["status"] == "error"
