"""Every endpoint that changes something must refuse viewers and limited tokens.

Walks the app's real routes, so a new endpoint without a check fails here.
"""
import os
import unittest.mock as mock

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

os.environ.setdefault("API_KEY", "test-ci-api-key-for-pytest-only")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only")
os.environ.setdefault("DATABASE_URL", "postgresql://localhost/test")
os.environ.setdefault("REDIS_URL", "redis://localhost/0")

from app import deps            # noqa: E402
from app.main import app       # noqa: E402
from app.routers import runs   # noqa: E402

# No login needed: they check a password, key or one-time token of their own
PUBLIC = {
    ("POST", "/api/auth/setup"), ("POST", "/api/auth/login"), ("POST", "/api/auth/logout"),
    ("POST", "/api/auth/forgot-password"), ("POST", "/api/auth/reset-password"), ("POST", "/api/auth/signup"),
    ("POST", "/api/invite/signup"), ("POST", "/webhook/{token}"), ("POST", "/run/{workflow}"),
}
# A viewer may use these: on their own account, or on a flow or workspace they were given access to
VIEWER_MAY = {
    ("POST", "/api/auth/change-password"), ("POST", "/api/workspaces/{workspace_id}/switch"),
    ("PUT", "/api/graphs/{graph_id}"), ("PUT", "/api/graphs/{graph_id}/alerts"),
    ("POST", "/api/graphs/{graph_id}/run"), ("POST", "/api/graphs/{graph_id}/nodes/{node_id}/test"),
    ("POST", "/api/graphs/{graph_id}/versions/{version_id}/restore"),
    ("POST", "/api/runs/{run_id}/cancel"), ("POST", "/api/runs/{run_id}/replay"), ("PUT", "/api/runs/{run_id}/note"),
    ("POST", "/api/approvals/{approval_id}/answer"),
    ("PATCH", "/api/workspaces/{workspace_id}"), ("PUT", "/api/workspaces/{workspace_id}/members"),
    ("DELETE", "/api/workspaces/{workspace_id}/members/{user_id}"),
}
RUN_TOKEN_MAY = {
    ("POST", "/api/approvals/{approval_id}/answer"),
    ("POST", "/api/graphs/{graph_id}/run"), ("POST", "/api/graphs/{graph_id}/nodes/{node_id}/test"),
    ("POST", "/api/runs/{run_id}/cancel"), ("POST", "/api/runs/{run_id}/replay"),
    ("POST", "/api/scripts/{name}/run"), ("POST", "/api/schedules/{sid}/run-now"), ("POST", "/api/workflows/{name}/run"),
}
MANAGE_ONLY_READS = {("GET", "/api/users"), ("GET", "/api/tokens"), ("GET", "/api/audit-log"), ("GET", "/api/auth/check")}

ROUTES = {(m, r.path): r for r in app.routes if isinstance(r, APIRoute) for m in r.methods}
CHANGES = sorted(k for k in ROUTES if k[0] not in ("GET", "HEAD", "OPTIONS") and k not in PUBLIC)


def call(key):
    """Call an endpoint with values that pass validation, so its own check runs."""
    method, path = key
    schema = app.openapi()
    op = schema["paths"].get(path, {}).get(method.lower(), {})

    def example(s):
        if "$ref" in s:
            s = schema["components"]["schemas"][s["$ref"].split("/")[-1]]
        for wrapper in ("anyOf", "allOf"):
            if wrapper in s:
                return example(s[wrapper][0])
        if s.get("type") == "object" or "properties" in s:
            return {k: example(s["properties"][k]) for k in s.get("required", [])}
        return {"integer": 1, "number": 1, "boolean": True, "array": []}.get(s.get("type"), "x")

    query = {p["name"]: "x" for p in op.get("parameters", []) if p["in"] == "query" and p.get("required")}
    body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
    url = path.replace("{provider}", "github")
    for name in ROUTES[key].param_convertors:
        url = url.replace("{%s}" % name, "1")
    client = TestClient(app, raise_server_exceptions=False, follow_redirects=False)
    r = client.request(method, url, params=query, json=example(body) if body else {}, headers={"x-api-token": "t"})
    assert r.status_code != 422, r.text
    return r


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    monkeypatch.setattr("app.core.db._get_pool", mock.Mock(side_effect=RuntimeError("no database in this test")))
    monkeypatch.setattr(deps, "touch_api_token", lambda th: None)
    monkeypatch.setattr(deps, "get_default_workspace", lambda: {"id": 1})


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr("app.auth.get_current_user", lambda request: None)
    return lambda scope: monkeypatch.setattr(deps, "get_api_token_by_hash", lambda th: {"name": "t", "scope": scope, "workspace_id": 1})


@pytest.mark.parametrize("key", [k for k in CHANGES if k not in VIEWER_MAY] + [
    ("GET", "/api/oauth/{provider}/start"), ("GET", "/api/auth/check")], ids=" ".join)
def test_viewer_is_refused(key, monkeypatch):
    monkeypatch.setattr("app.auth.get_current_user", lambda request: {"id": 5, "username": "v", "role": "viewer"})
    assert call(key).status_code == 403


@pytest.mark.parametrize("key", CHANGES + sorted(MANAGE_ONLY_READS), ids=" ".join)
def test_limited_tokens_are_refused(key, token):
    token("read")
    assert call(key).status_code == 403
    token("run")
    r = call(key)
    refused = r.status_code == 403 and "requires token scope" in r.text
    assert refused == (key not in RUN_TOKEN_MAY)


@pytest.mark.parametrize("path", ["/api/runs", "/api/graphs", "/api/templates", "/api/runs/queue", "/api/nodes"])
def test_read_token_can_read(path, token):
    token("read")
    assert call(("GET", path)).status_code != 403


@pytest.mark.parametrize("granted, allowed", [(None, False), ("viewer", False), ("runner", True)])
@pytest.mark.parametrize("path", ["cancel", "replay", "note"])
def test_viewer_needs_run_access_to_the_flow(path, granted, allowed, monkeypatch):
    monkeypatch.setattr("app.auth.get_current_user", lambda request: {"id": 5, "username": "v", "role": "viewer"})
    monkeypatch.setattr(deps, "get_flow_permission", lambda uid, gid: {"role": granted} if granted else None)
    monkeypatch.setattr(runs, "_resolve_workspace", lambda request, user: 1)
    conn = mock.MagicMock()
    conn.__enter__.return_value.cursor.return_value.fetchone.return_value = {
        "graph_id": 7, "workspace_id": 1, "status": "succeeded", "task_id": "t", "initial_payload": "{}"}
    monkeypatch.setattr("app.core.db.get_conn", lambda: conn)
    key = ("PUT" if path == "note" else "POST", "/api/runs/{run_id}/" + path)
    assert (call(key).status_code != 403) == allowed


VIEWER = {"id": 5, "username": "v", "role": "viewer"}


@pytest.mark.parametrize("path", ["/api/runs/by-task/{task_id}", "/api/runs/{task_id}/stream", "/api/runs/{run_id}/payload"])
@pytest.mark.parametrize("graph_id, status", [(7, 200), (8, 403), (None, 403)])
def test_viewer_only_opens_runs_of_their_flows(path, graph_id, status, monkeypatch):
    run = {"graph_id": graph_id, "workspace_id": 1, "status": "succeeded", "traces": [], "initial_payload": "{}"}
    conn = mock.MagicMock()
    conn.__enter__.return_value.cursor.return_value.fetchone.return_value = run
    monkeypatch.setattr("app.core.db.get_conn", lambda: conn)
    monkeypatch.setattr("app.auth.get_current_user", lambda request: VIEWER)
    monkeypatch.setattr(runs, "get_run_by_task", lambda task_id: run)
    monkeypatch.setattr(runs, "_resolve_workspace", lambda request, user: 1)
    monkeypatch.setattr(deps, "get_flow_permission", lambda uid, gid: {"role": "viewer"} if gid == 7 else None)
    assert call(("GET", path)).status_code == status


def test_viewer_lists_are_limited_to_their_flows(monkeypatch):
    monkeypatch.setattr("app.auth.get_current_user", lambda request: VIEWER)
    monkeypatch.setattr(deps, "get_permitted_graph_ids", lambda uid: [7])
    monkeypatch.setattr(runs, "reconcile_runs", lambda: None)
    for module in ("runs", "admin", "schedules"):
        monkeypatch.setattr(f"app.routers.{module}._resolve_workspace", lambda request, user: 1, raising=False)
    monkeypatch.setattr(deps, "_resolve_workspace", lambda request, user: 1)
    for path, target in {
        "/api/runs": "app.routers.runs.list_runs",
        "/api/schedules": "app.routers.schedules.list_schedules",
        "/api/metrics": "app.core.db.get_run_metrics",
        "/api/analytics/flows": "app.core.db.get_flow_analytics",
        "/api/analytics/daily": "app.core.db.get_daily_analytics",
    }.items():
        query = mock.Mock(return_value=[])
        monkeypatch.setattr(target, query)
        assert call(("GET", path)).status_code == 200
        assert query.call_args.kwargs["graph_ids"] == [7], path


@pytest.mark.parametrize("path", ["/api/runlogs", "/api/runlogs/{filename}", "/api/approvals",
                                  "/api/scripts", "/api/scripts/{name}", "/api/workflows"])
def test_viewer_cannot_read_logs_approval_links_or_scripts(path, monkeypatch):
    monkeypatch.setattr("app.auth.get_current_user", lambda request: VIEWER)
    assert call(("GET", path)).status_code == 403


@pytest.mark.parametrize("caller, sent", [
    ({"id": 1, "username": "o", "role": "owner"}, True),
    ({"id": 5, "username": "v", "role": "viewer", "flow": "viewer"}, False),
    ({"id": 5, "username": "v", "role": "viewer", "flow": "runner"}, True),
    ({"id": 0, "username": "t", "role": "owner", "token_scope": "read"}, False),
    ({"id": 0, "username": "t", "role": "owner", "token_scope": "run"}, True),
])
def test_webhook_token_is_only_sent_to_those_who_may_run(caller, sent, monkeypatch):
    from app.routers import graphs
    flow = {"id": 7, "name": "f", "slug": "s", "workspace_id": 1, "graph_json": "{}", "webhook_token": "sekret"}
    monkeypatch.setattr("app.auth.get_current_user", lambda request: caller)
    monkeypatch.setattr(deps, "get_flow_permission", lambda uid, gid: {"role": caller["flow"]})
    monkeypatch.setattr(deps, "get_permitted_graph_ids", lambda uid: [7])
    monkeypatch.setattr(graphs, "_resolve_workspace", lambda request, user: 1)
    monkeypatch.setattr(graphs, "list_graphs", lambda **kw: [flow])
    monkeypatch.setattr(graphs, "count_graphs", lambda **kw: 1)
    monkeypatch.setattr(graphs, "get_graph", lambda gid: flow)
    monkeypatch.setattr(graphs, "get_graph_by_slug", lambda slug, workspace_id: flow)
    for path in ("/api/graphs", "/api/graphs/7", "/api/graphs/by-slug/s"):
        r = TestClient(app).get(path)
        assert r.status_code == 200
        assert ("sekret" in r.text) is sent, path


def test_viewer_gets_no_webhook_tokens_from_rate_limits(monkeypatch):
    from app.routers import runs
    monkeypatch.setattr("app.auth.get_current_user", lambda request: VIEWER)
    monkeypatch.setattr(runs, "get_ratelimit_policy", lambda: {"limit": 60, "window": 60})
    monkeypatch.setattr(runs._redis, "from_url", lambda *a, **kw: pytest.fail("counters were read"))
    assert TestClient(app).get("/api/settings/ratelimit").json() == {"limit": 60, "window": 60, "counters": []}


FLOW_ROUTES = sorted(k for k in ROUTES if "{graph_id}" in k[1] and k[0] not in ("HEAD", "OPTIONS"))


@pytest.mark.parametrize("key", FLOW_ROUTES, ids=" ".join)
def test_flow_of_another_workspace_is_not_found(key, monkeypatch):
    from app.routers import graphs
    monkeypatch.setattr("app.auth.get_current_user", lambda request: {"id": 2, "username": "a", "role": "admin"})
    monkeypatch.setattr(graphs, "_resolve_workspace", lambda request, user: 1)
    flow = {"id": 1, "name": "f", "slug": "s", "workspace_id": 2, "graph_json": "{}", "webhook_token": "t"}
    monkeypatch.setattr(graphs, "get_graph", lambda graph_id: flow)
    r = call(key)
    assert (r.status_code, r.json()["detail"]) == (404, "Graph not found")
    flow["workspace_id"] = 1
    # Right workspace: next comes the caller's role on the flow
    monkeypatch.setattr(graphs, "_check_flow_access", mock.Mock(side_effect=HTTPException(418)))
    assert call(key).status_code == 418


@pytest.mark.parametrize("path", ["/api/runs/by-task/{task_id}", "/api/runs/{task_id}/stream"])
@pytest.mark.parametrize("run_workspace, status", [(1, 200), (2, 404), (None, 200)])
def test_run_of_another_workspace_is_not_found(path, run_workspace, status, monkeypatch):
    run = {"graph_id": 7, "workspace_id": run_workspace, "status": "succeeded", "traces": []}
    monkeypatch.setattr("app.auth.get_current_user", lambda request: {"id": 2, "username": "a", "role": "admin"})
    monkeypatch.setattr(runs, "get_run_by_task", lambda task_id: run)
    monkeypatch.setattr(runs, "_resolve_workspace", lambda request, user: 1)
    assert call(("GET", path)).status_code == status
