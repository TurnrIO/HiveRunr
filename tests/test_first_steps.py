"""The checklist on the Dashboard."""
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_run_stats_sql import db  # noqa: F401 — a fixture

OWNER = {"id": 1, "username": "o", "role": "owner"}


@pytest.fixture
def steps(monkeypatch):
    """steps(done, role) -> the answer, with a fake database."""
    settings = {}
    monkeypatch.setattr("app.deps._resolve_workspace", lambda request, user: 7)
    monkeypatch.setattr("app.core.db.get_setting", lambda key, default="": settings.get(key, default))
    monkeypatch.setattr("app.core.db.set_setting", settings.__setitem__)
    for name in ("AGENTMAIL_API_KEY", "AGENTMAIL_FROM", "OWNER_EMAIL"):
        monkeypatch.delenv(name, raising=False)

    def get(done=(), role="owner"):
        monkeypatch.setattr("app.auth.get_current_user", lambda request: {**OWNER, "role": role})
        monkeypatch.setattr("app.core.db.get_first_steps", lambda ws, names: {
            "example_id": 3, **{k: k in done for k in ("credential", "run", "flow")}})
        return TestClient(app).get("/api/first-steps")

    get.settings = settings
    return get


ALL = ("credential", "run", "flow")


def test_shows_what_is_left(steps):
    assert steps(["run"]).json() == {"show": True, "example_id": 3, "done": {
        "run": True, "credential": False, "flow": False, "email": False}}


def test_goes_away_for_good_when_all_is_done(steps, monkeypatch):
    assert steps(ALL).json()["show"] is True   # email is not set up
    for name in ("AGENTMAIL_API_KEY", "AGENTMAIL_FROM", "OWNER_EMAIL"):
        monkeypatch.setenv(name, "x")
    assert steps(ALL).json() == {"show": False}
    assert steps([]).json() == {"show": False}   # also after old runs were deleted


def test_admin_has_no_email_step(steps):
    assert "email" not in steps([], "admin").json()["done"]
    assert steps(ALL, "admin").json()["show"] is False
    assert steps.settings == {}   # the owner still sees it


def test_hide(steps):
    steps()
    assert TestClient(app).post("/api/first-steps/hide").status_code == 200
    assert steps().json() == {"show": False}
    assert list(steps.settings) == ["first_steps_hidden:7"]


def test_viewer_is_refused(steps):
    assert steps(role="viewer").status_code == 403


def test_looks_at_one_workspace(db):  # noqa: F811
    a, b = (db.create_workspace(f"Steps {n}", slug=f"steps-{n}")["id"] for n in "ab")
    graphs = []
    nothing = {"credential": False, "run": False, "flow": False, "example_id": None}
    try:
        assert db.get_first_steps(a, ["x"]) == nothing
        for name, enabled in (("one", True), ("two", True), ("off", False)):
            graphs.append(db.create_graph(name, "", "{}", workspace_id=a, enabled=enabled, is_example=True)["id"])
        assert db.get_first_steps(a, ["off", "two", "one"]) == {**nothing, "example_id": graphs[1]}
        graphs.append(db.create_graph("mine", "", json.dumps({}), workspace_id=a)["id"])
        with db.get_conn() as conn:
            conn.cursor().execute("INSERT INTO credentials (name, type, secret, workspace_id) VALUES ('steps', 'x', 'x', %s)", (a,))
            for status in ("failed", "succeeded"):
                conn.cursor().execute("INSERT INTO runs (task_id, graph_id, status, workspace_id) VALUES (%s, %s, %s, %s)",
                                      (f"steps-{status}", graphs[0], status, a))
        assert db.get_first_steps(a, []) == {"credential": True, "run": True, "flow": True, "example_id": None}
        assert db.get_first_steps(b, ["one"]) == nothing
    finally:
        with db.get_conn() as conn:
            conn.cursor().execute("DELETE FROM runs WHERE task_id LIKE 'steps-%'")
            conn.cursor().execute("DELETE FROM credentials WHERE name = 'steps'")
        for g in graphs:
            db.delete_graph(g)
        db.delete_workspace(a)
        db.delete_workspace(b)
