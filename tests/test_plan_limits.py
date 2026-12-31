"""The plan of a workspace limits its flows, members and runs. Needs a PostgreSQL, which CI provides."""
import os
import subprocess
import sys
import types
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import psycopg2
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import scheduler
from app.core.db import PlanLimitReached
from app.main import app
from app.routers import auth, workspaces
from tests.test_run_stats_sql import db  # noqa: F401 — a fixture

URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def ws(db, monkeypatch):  # noqa: F811
    """A workspace on the smallest plan, and a way to add people."""
    monkeypatch.setitem(db.PLAN_LIMITS, "free", {"flows": 2, "members": 2, "runs": 3})
    made = db.create_workspace("limits", slug=f"limits-{uuid.uuid4().hex[:8]}", plan="free")
    people = []

    def person():
        name = uuid.uuid4().hex
        people.append(db.create_user(name, f"{name}@x.example", "x", "viewer")["id"])
        return people[-1]

    yield types.SimpleNamespace(id=made["id"], person=person, used=lambda what: db.get_workspace_usage(made["id"])[what])
    with db.get_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM runs WHERE workspace_id=%s", (made["id"],))
        cur.execute("DELETE FROM graph_workflows WHERE workspace_id=%s", (made["id"],))
        cur.execute("DELETE FROM users WHERE id = ANY(%s)", (people,))
    db.delete_workspace(made["id"])


def run(db, ws, **kw):  # noqa: F811
    db.record_run(f"limit-{uuid.uuid4()}", ws.id, **(kw or {"workflow": "x"}))


def test_flows(db, ws):  # noqa: F811
    first = db.create_graph("a", "", "{}", workspace_id=ws.id)["id"]
    db.duplicate_graph(first)
    with pytest.raises(db.PlanLimitReached, match="allows 2 flows"):
        db.duplicate_graph(first)
    assert ws.used("flows") == {"used": 2, "limit": 2}
    db.delete_graph(first)
    db.create_graph("b", "", "{}", workspace_id=ws.id)


def test_members(db, ws):  # noqa: F811
    one, two, three = ws.person(), ws.person(), ws.person()
    db.set_workspace_member(ws.id, one, "owner")
    db.check_room_for_member(ws.id)
    db.add_workspace_viewer(ws.id, two)
    for add in (lambda: db.add_workspace_viewer(ws.id, three), lambda: db.set_workspace_member(ws.id, three, "admin"),
                lambda: db.check_room_for_member(ws.id), lambda: db.check_room_for_member(ws.id, three)):
        with pytest.raises(db.PlanLimitReached, match="allows 2 members"):
            add()
    # Who is a member already is not affected
    db.check_room_for_member(ws.id, two)
    db.add_workspace_viewer(ws.id, one)
    db.set_workspace_member(ws.id, two, "admin")
    assert {m["user_id"]: m["role"] for m in db.list_workspace_members(ws.id)} == {one: "owner", two: "admin"}


def test_runs(db, ws):  # noqa: F811
    for _ in range(3):
        run(db, ws)
    with pytest.raises(db.PlanLimitReached, match="3 runs in 24 hours"):
        run(db, ws)
    db.clear_runs(ws.id)   # does not make room
    assert ws.used("runs") == {"used": 3, "limit": 3}
    with db.get_conn() as conn:
        conn.cursor().execute("UPDATE workspace_runs SET hour = hour - INTERVAL '25 hours' WHERE workspace_id=%s", (ws.id,))
    run(db, ws)
    assert ws.used("runs")["used"] == 1


def test_two_at_once_do_not_share_the_last_place(db, ws):  # noqa: F811
    def attempt(_):
        try:
            run(db, ws)
            return True
        except db.PlanLimitReached:
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(24))) == 3
    assert ws.used("runs")["used"] == 3


def test_no_limits_and_no_workspace(db, ws):  # noqa: F811
    db.update_workspace(ws.id, plan="enterprise")
    for _ in range(5):
        run(db, ws)
    assert ws.used("runs") == {"used": 5, "limit": None}
    db.update_workspace(ws.id, plan="free")   # more than the plan allows: kept, but nothing is added
    with pytest.raises(db.PlanLimitReached):
        run(db, ws)
    task_id = f"limit-{uuid.uuid4()}"
    db.record_run(task_id, None, workflow="x")
    with db.get_conn() as conn:
        conn.cursor().execute("DELETE FROM runs WHERE task_id=%s", (task_id,))


def test_refused_runs_are_shown_once_a_day_and_not_counted(db, ws):  # noqa: F811
    graph_id = db.create_graph("a", "", "{}", workspace_id=ws.id)["id"]
    for target in ({"graph_id": graph_id}, {"workflow": "s"}) * 2:
        db.record_refused_run(ws.id, "full", **target)
    with db.get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT graph_id, workflow, status, result->>'error' FROM runs WHERE workspace_id=%s ORDER BY id", (ws.id,))
        assert cur.fetchall() == [(graph_id, None, "failed", "full"), (None, "s", "failed", "full")]
    assert ws.used("runs")["used"] == 0


@pytest.mark.parametrize("target, shown", [
    ({"graph_id": 7}, {"graph_id": 7, "workflow": None}),
    ({"workflow": "script:tidy"}, {"graph_id": None, "workflow": "tidy"}),
])
def test_schedule_over_the_limit(monkeypatch, target, shown):
    def full(*a, **k):
        raise PlanLimitReached("runs", 3)

    refused, deleted = [], []
    monkeypatch.setattr("app.core.db.get_graph", lambda i: {"id": i, "workspace_id": 2, "enabled": True, "priority": 5})
    monkeypatch.setattr("app.core.dispatch.dispatch_graph", full)
    monkeypatch.setattr(scheduler, "record_run", full)
    monkeypatch.setattr(scheduler, "record_refused_run", lambda ws, reason, **kw: refused.append((ws, kw)))
    monkeypatch.setattr(scheduler, "delete_schedule", deleted.append)
    scheduler._make_job({"id": 1, "payload": {}, "workspace_id": 2, "run_at": "2026-12-31", **target})()
    assert refused == [(2, shown)] and deleted == [1]


def test_answers_say_why(monkeypatch):
    user = {"id": 1, "username": "o", "role": "owner"}
    monkeypatch.setattr("app.auth.get_current_user", lambda request: user)
    monkeypatch.setattr(workspaces, "get_workspace", lambda i: {"id": i, "plan": "free", "slug": "x"})
    http = TestClient(app)
    for what, status in (("members", 403), ("runs", 429)):
        def full(*a, _what=what):
            raise PlanLimitReached(_what, 3)
        monkeypatch.setattr(workspaces, "get_user_by_id", lambda i: {"username": "u"})
        monkeypatch.setattr(workspaces, "set_workspace_member", full)
        r = http.put("/api/workspaces/2/members", json={"user_id": 5})
        assert r.status_code == status and "allows 3 " + what in r.json()["detail"]


@pytest.mark.parametrize("user, allowed", [
    ({"id": 1, "role": "owner"}, True),
    ({"id": 2, "role": "admin"}, False),
    ({"id": 0, "role": "owner", "token_scope": "manage", "token_workspace_id": 2}, False),
])
def test_only_the_owner_changes_the_plan(monkeypatch, user, allowed):
    changes = []
    monkeypatch.setattr(workspaces, "_check_admin", lambda request: {"username": "u", **user})
    monkeypatch.setattr(workspaces, "get_workspace_member", lambda w, u: {"role": "owner"})
    monkeypatch.setattr(workspaces, "get_workspace", lambda i: {"id": i, "plan": "free", "slug": "x"})
    monkeypatch.setattr(workspaces, "update_workspace", lambda i, **kw: changes.append(kw["plan"]) or {})
    monkeypatch.setattr(workspaces, "log_audit", lambda *a, **k: None)
    http = TestClient(app)
    assert http.patch("/api/workspaces/2", json={"name": "n", "plan": "free"}).status_code == 200   # the plan it has
    assert http.patch("/api/workspaces/2", json={"plan": "enterprise"}).status_code == (200 if allowed else 403)
    assert changes == ["free", "enterprise"][:1 + allowed]


def test_a_full_workspace_makes_no_account_and_keeps_the_invite(monkeypatch):
    def full(*a):
        raise PlanLimitReached("members", 3)

    never = lambda *a, **k: pytest.fail("must not be reached")  # noqa: E731
    monkeypatch.setattr(auth.limiter, "enabled", False)
    monkeypatch.setattr(auth, "check_room_for_member", full)
    monkeypatch.setattr(auth, "get_invite_by_hash", lambda h: {"graph_id": 7, "email": "a@x.example", "role": "viewer"})
    monkeypatch.setattr(auth, "get_graph", lambda i: {"id": 7, "workspace_id": 2})
    monkeypatch.setattr(auth, "username_taken", lambda n: False)
    monkeypatch.setattr(auth, "create_user", never)
    monkeypatch.setattr(auth, "consume_invite_token", never)
    monkeypatch.setattr(auth, "_resolve_workspace", lambda r, u: 2)
    monkeypatch.setattr(auth, "_require_writer", lambda r: {"username": "o", "role": "owner"})
    http = TestClient(app)
    new = {"username": "new", "password": "password1"}
    for account in (None, {"id": 5}):
        monkeypatch.setattr(auth, "get_user_by_email", lambda e, _a=account: _a)
        assert http.get("/api/invite/accept?token=t").status_code == 403
    monkeypatch.setattr(auth, "get_user_by_email", lambda e: None)
    assert http.post("/api/invite/signup", json={"token": "t", **new}).status_code == 403
    assert http.post("/api/users", json={"email": "a@x.example", **new}).status_code == 403


def test_viewers_do_not_see_the_usage(monkeypatch):
    monkeypatch.setattr(workspaces, "_check_admin", lambda request: {"id": 5, "role": "viewer"})
    monkeypatch.setattr(workspaces, "get_workspace", lambda i: {"id": i, "plan": "free"})
    monkeypatch.setattr(workspaces, "get_workspace_member", lambda w, u: {"role": "viewer"})
    with pytest.raises(HTTPException) as refused:
        workspaces.api_workspace_usage(2, None)
    assert refused.value.status_code == 403


@pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
def test_update_keeps_everyone_working():
    """Owners join the default workspace and start in it; nobody gets a limit they did not choose."""
    admin = psycopg2.connect(URL)
    admin.autocommit = True
    admin.cursor().execute("DROP DATABASE IF EXISTS plan_limits")
    admin.cursor().execute("CREATE DATABASE plan_limits")
    url = urlsplit(URL)._replace(path="/plan_limits").geturl()

    def upgrade(version):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", version], check=True, capture_output=True,
                       cwd=Path(__file__).parent.parent, env={**os.environ, "DATABASE_URL": url})

    conn = None
    try:
        upgrade("0022")
        conn = psycopg2.connect(url)
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute("INSERT INTO workspaces (name, slug, plan) VALUES ('Acme', 'acme', 'free'), ('Big', 'big', 'pro')")
        cur.execute("INSERT INTO users (username, email, password_hash, role, created_at) VALUES "
                    "('boss', 'b', 'x', 'owner', NOW() - INTERVAL '9 days'), ('guest', 'g', 'x', 'viewer', NOW())")
        cur.execute("INSERT INTO workspace_members (workspace_id, user_id, role) SELECT w.id, u.id, 'owner' "
                    "FROM workspaces w, users u WHERE slug='acme' AND username='boss'")
        cur.execute("INSERT INTO runs (task_id, status, workspace_id, created_at) SELECT 't' || n, 'failed', w.id, "
                    "NOW() - n * INTERVAL '20 hours' FROM workspaces w, generate_series(0, 3) n WHERE slug='acme'")
        upgrade("head")
        cur.execute("SELECT slug, plan FROM workspaces ORDER BY slug")
        assert cur.fetchall() == [("acme", "enterprise"), ("big", "pro"), ("default", "enterprise")]
        cur.execute("SELECT u.username, w.slug, m.role FROM workspace_members m JOIN users u ON u.id = m.user_id "
                    "JOIN workspaces w ON w.id = m.workspace_id ORDER BY m.joined_at")
        assert cur.fetchall() == [("boss", "default", "owner"), ("boss", "acme", "owner")]
        cur.execute("SELECT SUM(runs) FROM workspace_runs")
        assert cur.fetchone()[0] == 2
    finally:
        if conn:
            conn.close()
        admin.cursor().execute("DROP DATABASE plan_limits WITH (FORCE)")
        admin.close()
