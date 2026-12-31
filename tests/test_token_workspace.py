"""An API token only works in the workspace it was made in."""
import re
import unittest.mock as mock

import pytest
from fastapi.testclient import TestClient

from app import deps
from app.main import app
from tests.test_endpoint_permissions import PUBLIC, ROUTES, call
from tests.test_run_stats_sql import db  # noqa: F401 — a fixture

# The same for every workspace, or only counts
SHARED = {
    "/api/auth/me", "/api/auth/change-password", "/api/auth/status", "/api/version", "/api/nodes",
    "/api/templates", "/api/templates/{slug}", "/api/oauth/providers", "/api/system/status", "/api/runs/queue",
    "/api/prometheus", "/api/prometheus/metrics", "/api/schedules/next-run",
    # Return the workspace of the token, see test_token_sees_its_own_workspace
    "/api/workspaces/my/list",
    # Checked by a one-time token or a signed-in user, API tokens do not work here
    "/api/invite/accept", "/api/oauth/{provider}/callback", "/api/approvals", "/api/approvals/{token}/approve",
    "/api/approvals/{token}/reject", "/api/approvals/{token}/status",
}
# Need a real request; they use _resolve_workspace, or are tested below
OTHERS = {("GET", "/api/workspaces"), ("GET", "/api/credentials"), ("GET", "/api/oauth/{provider}/start"),
          ("POST", "/api/runs/bulk-delete"), ("POST", "/api/schedules"),
          ("GET", "/api/first-steps"), ("POST", "/api/first-steps/hide")}
GUARDED = sorted(k for k in ROUTES if k[1].startswith("/api/") and k[0] not in ("HEAD", "OPTIONS")
                 and k not in PUBLIC and k[1] not in SHARED and k not in OTHERS)


@pytest.fixture
def token(monkeypatch):
    """Requests carry a token of workspace 2; the default workspace is 1."""
    row = {"name": "t", "scope": "manage", "workspace_id": 2}
    monkeypatch.setattr("app.auth.get_current_user", lambda request: None)
    monkeypatch.setattr(deps, "get_api_token_by_hash", lambda th: row)
    monkeypatch.setattr(deps, "touch_api_token", lambda th: None)
    monkeypatch.setattr(deps, "get_default_workspace", lambda: {"id": 1})
    return row


@pytest.mark.parametrize("key", GUARDED, ids=" ".join)
def test_token_cannot_reach_another_workspace(key, token, monkeypatch):
    """Everything in the database belongs to workspace 1 here, and so do the IDs in the address."""
    found = {"id": 1, "graph_id": 1, "workspace_id": 1, "name": "x", "status": "succeeded", "task_id": "t",
             "graph_json": "{}", "initial_payload": "{}", "node_id": None, "role": "viewer", "username": "u"}
    asked = []
    cursor = mock.MagicMock()
    # A name or address for something new is always free
    cursor.fetchone.side_effect = lambda: None if asked and re.search(r"WHERE (slug|name)=%s", asked[-1][0]) else found
    cursor.fetchall.return_value = []
    cursor.execute.side_effect = lambda sql, params=None: asked.append((" ".join(sql.split()), params))
    conn = mock.MagicMock()
    conn.__enter__.return_value.cursor.return_value = cursor
    monkeypatch.setattr("app.core.db._get_pool", mock.Mock(return_value=mock.MagicMock()))
    monkeypatch.setattr("app.core.db.get_conn", lambda: conn)
    for module in ("runs", "graphs", "schedules", "credentials", "admin", "auth", "approvals"):
        monkeypatch.setattr(f"app.routers.{module}.get_conn", lambda: conn, raising=False)
    r = call(key)
    if r.status_code in (403, 404):
        return
    # Allowed: then it asked for the data of workspace 2
    assert any("workspace_id" in sql and 2 in (params.values() if isinstance(params, dict) else params or [])
               for sql, params in asked), f"{r.status_code} without asking for a workspace: {asked}"


@pytest.mark.parametrize("path", ["/api/graphs", "/api/runs", "/api/credentials", "/api/schedules", "/api/metrics", "/api/tokens"])
def test_asking_for_another_workspace_is_refused(path, token):
    client = TestClient(app, raise_server_exceptions=False)
    r = client.get(path, headers={"x-api-token": "t", "X-Workspace-Id": "1"})
    assert (r.status_code, r.json()["detail"]) == (403, "This API token belongs to another workspace")


def test_cookie_does_not_change_the_workspace(token):
    request = mock.Mock(headers={}, cookies={"hr_workspace": "1"})
    assert deps._resolve_workspace(request, {"id": 0, "role": "owner", "token_scope": "read", "token_workspace_id": 2}) == 2


def test_token_sees_its_own_workspace(token, monkeypatch):
    monkeypatch.setattr("app.routers.workspaces.get_workspace", lambda wid: {"id": wid})
    monkeypatch.setattr("app.routers.workspaces.list_workspaces", lambda: pytest.fail("listed them all"))
    for path in ("/api/workspaces", "/api/workspaces/my/list"):
        assert call(("GET", path)).json() == [{"id": 2}]


def test_token_of_a_deleted_workspace_is_refused(token):
    token["workspace_id"] = None
    assert call(("GET", "/api/graphs")).status_code == 401


def test_token_of_the_default_workspace_manages_the_install(token, monkeypatch):
    token["workspace_id"] = 1
    monkeypatch.setattr("app.routers.auth.list_users", lambda: [])
    assert call(("GET", "/api/users")).status_code == 200


def test_first_steps_are_those_of_its_own_workspace(token, monkeypatch):
    asked = []
    monkeypatch.setattr("app.core.db.get_setting", lambda key, default="": asked.append(key))
    monkeypatch.setattr("app.core.db.set_setting", lambda key, value: asked.append(key))
    monkeypatch.setattr("app.core.db.get_first_steps", lambda ws, names: asked.append(ws) or {"run": False, "example_id": None})
    assert call(("GET", "/api/first-steps")).status_code == call(("POST", "/api/first-steps/hide")).status_code == 200
    assert asked == ["first_steps_hidden:2", 2, "first_steps_hidden:2"]


def test_token_cannot_schedule_a_script(token):
    client = TestClient(app, raise_server_exceptions=False)
    body = {"name": "x", "workflow": "cleanup_old_runs", "cron": "* * * * *"}
    r = client.post("/api/schedules", json=body, headers={"x-api-token": "t"})
    assert r.status_code == 403


def test_runs_without_a_workspace_belong_to_the_default_one(db):  # noqa: F811
    other = db.create_workspace("Token test", slug="token-test")["id"]
    try:
        with db.get_conn() as conn:
            conn.cursor().execute("INSERT INTO runs (task_id, workflow, status) VALUES ('no-ws', 'x', 'failed')")
        default = db.get_default_workspace()["id"]
        assert "no-ws" in [r["task_id"] for r in db.list_runs(workspace_id=default)["runs"]]
        assert db.list_runs(workspace_id=other)["runs"] == []
        assert db.get_run_metrics(workspace_id=default)["recent"] and not db.get_run_metrics(workspace_id=other)["recent"]
        assert db.get_flow_analytics(7, workspace_id=default) and not db.get_flow_analytics(7, workspace_id=other)
        assert not any(d["total"] for d in db.get_daily_analytics(7, workspace_id=other))
        # Deleting a workspace deletes its tokens
        db.create_api_token("t", "hash-of-t", None, workspace_id=other)
        db.delete_workspace(other)
        assert db.get_api_token_by_hash("hash-of-t") is None
    finally:
        db.delete_workspace(other)
        with db.get_conn() as conn:
            conn.cursor().execute("DELETE FROM runs WHERE task_id = 'no-ws'")
