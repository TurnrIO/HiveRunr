"""Wait for Approval: the links in the email, and answers given in HiveRunr."""
import types
import unittest.mock as mock
import uuid

import pytest
from fastapi.testclient import TestClient

from tests.test_endpoint_permissions import app  # first: it sets what the app needs to start
from app import deps
from app.nodes import action_wait_for_approval as step
from app.nodes._utils import StepError
from app.routers import approvals
from tests.test_run_stats_sql import db  # noqa: F401 — a fixture

ADMIN = {"id": 1, "username": "a", "role": "admin"}
VIEWER = {"id": 5, "username": "v", "role": "viewer"}


@pytest.fixture
def ask(db, monkeypatch):  # noqa: F811
    """ask(email) runs the step in a flow called <b>; it waits until answers[] gets an entry."""
    kept, answers = {}, []
    client = mock.Mock(get=lambda key: kept.get(key), setex=lambda key, seconds, value: kept.update({key: value.encode()}))
    monkeypatch.setattr("redis.from_url", lambda *a, **kw: client)
    monkeypatch.setattr("app.core.db.get_conn", db.get_conn)
    monkeypatch.setattr(approvals, "get_conn", db.get_conn)
    monkeypatch.setattr(approvals, "log_audit", mock.Mock())
    workspace = db.get_default_workspace()["id"]
    monkeypatch.setattr(approvals, "_resolve_workspace", lambda request, user: workspace)
    monkeypatch.setattr(deps, "get_flow_permission", lambda uid, gid: None)
    sent = mock.Mock()
    monkeypatch.setattr(step, "_send_approval_email", sent)
    graph = db.create_graph("<b>", "", "{}", workspace_id=workspace)["id"]
    task = f"approval-{uuid.uuid4().hex}"
    with db.get_conn() as conn:
        conn.cursor().execute("INSERT INTO runs (task_id, graph_id, workspace_id, status) VALUES (%s,%s,%s,'running')",
                              (task, graph, workspace))

    def run(email, answer):
        monkeypatch.setattr(step.time, "sleep", lambda seconds: answers.append(answer()))
        config = {"approver_email": email, "subject": "Go?", "message": "m", "timeout_hours": "1"}
        return step.run(config, {}, {"__task_id": task}, mock.Mock(), _nid="n", workspace_id=workspace)

    yield types.SimpleNamespace(run=run, answers=answers, sent=sent, graph=graph, workspace=workspace, task=task, db=db)
    with db.get_conn() as conn:
        conn.cursor().execute("DELETE FROM approvals WHERE task_id=%s", (task,))
        conn.cursor().execute("DELETE FROM runs WHERE task_id=%s", (task,))
    db.delete_graph(graph)


def as_user(monkeypatch, user):
    monkeypatch.setattr("app.auth.get_current_user", lambda request: user)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("link, approved", [("approve", True), ("reject", False)])
def test_link_in_the_email_answers(ask, monkeypatch, link, approved):
    client = as_user(monkeypatch, None)

    def click():
        url = ask.sent.call_args.args[3 if approved else 4]
        first, second = (client.get(url.split("localhost", 1)[-1]) for _ in range(2))
        assert first.status_code == 200 and "&lt;b&gt;" in first.text and "<b>" not in first.text
        assert "already" in second.text
        # The one it was sent to has to answer
        assert as_user(monkeypatch, ADMIN).get("/api/approvals/waiting").json() == []

    monkeypatch.setenv("APP_URL", "http://localhost")
    out = ask.run("ann@x.test", click)
    assert out["approved"] is approved and len(ask.answers) == 1


@pytest.mark.parametrize("approved", [True, False])
def test_answer_in_hiverunr(ask, monkeypatch, approved):
    def answer():
        client = as_user(monkeypatch, VIEWER)
        assert client.get("/api/approvals/waiting").json() == []   # may not run this flow
        client = as_user(monkeypatch, ADMIN)
        [row] = [r for r in client.get("/api/approvals/waiting").json() if r["graph_id"] == ask.graph]
        assert (row["subject"], row["graph_name"], "token" in row) == ("Go?", "<b>", False)
        url = f"/api/approvals/{row['id']}/answer"
        assert as_user(monkeypatch, VIEWER).post(url, json={"approved": True}).status_code == 403
        monkeypatch.setattr(approvals, "_resolve_workspace", lambda request, user: ask.workspace + 1)
        assert as_user(monkeypatch, ADMIN).post(url, json={"approved": True}).status_code == 404
        monkeypatch.setattr(approvals, "_resolve_workspace", lambda request, user: ask.workspace)
        assert client.post(url, json={"approved": approved}).status_code == 200
        assert client.post(url, json={"approved": True}).status_code == 404   # once

    assert ask.run("", answer)["approved"] is approved
    ask.sent.assert_not_called()


def test_a_stopped_run_no_longer_asks(ask, monkeypatch):
    def stop():
        ask.db.update_run(ask.task, "cancelled")
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        ask.run("", stop)
    assert ask.graph not in [r["graph_id"] for r in as_user(monkeypatch, ADMIN).get("/api/approvals/waiting").json()]


def test_a_single_step_cannot_wait_for_an_answer_in_hiverunr():
    with pytest.raises(StepError, match="run of the whole flow"):
        step.run({"approver_email": ""}, {}, {}, mock.Mock())
