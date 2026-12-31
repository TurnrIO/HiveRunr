"""A step that fails makes the run fail, however the step reports it."""
import json
import os
from unittest import mock

import httpx
import pytest

from app.core.executor import run_graph, run_one_node
from tests.test_run_stats_sql import db  # noqa: F401 — a fixture

FAILED = {"__error": "service said no", "sent": False}


def node(nid, ntype="test.step", config=None, **data):
    return {"id": nid, "type": ntype, "data": {"label": nid, "config": config or {}, **data}}


def graph(*nodes, edges=(), **extra):
    return {"nodes": list(nodes), "edges": [
        {"id": f"{s}-{t}", "source": s, "target": t, "sourceHandle": h[0] if h else None} for s, t, *h in edges], **extra}


@pytest.fixture
def step(monkeypatch):
    """Handler of the 'test.step' type; the other types are the real ones."""
    import app.nodes
    handler, real = mock.Mock(return_value={"sent": True}), app.nodes.get_handler
    monkeypatch.setattr("app.nodes.get_handler", lambda t: handler if t == "test.step" else real(t))
    monkeypatch.setattr("app.core.db.load_all_credentials", lambda *a, **k: {})
    return handler


@pytest.mark.parametrize("parallel", [False, True])
def test_reported_error_fails_the_run_and_keeps_the_steps(step, parallel):
    step.return_value = FAILED
    g = graph(node("start", "trigger.manual"), node("slack"), node("after", "action.log"),
              edges=[("start", "slack"), ("slack", "after")], parallel=parallel)
    events = []
    with pytest.raises(RuntimeError, match="service said no") as e:
        run_graph(g, node_callback=events.append)
    assert [(t["node_id"], t["status"], t["error"]) for t in e.value.traces] == [
        ("start", "ok", None), ("slack", "error", "service said no")]
    assert events[-1]["status"] == "error"


def test_reported_error_is_retried(step):
    step.side_effect = [FAILED, {"sent": True}]
    result = run_graph(graph(node("a", retry_max=2, retry_delay=0)))
    assert (result["traces"][0]["status"], result["traces"][0]["attempts"]) == ("ok", 2)


def test_step_that_may_fail_lets_the_run_go_on(step):
    step.return_value = FAILED
    g = graph(node("a", fail_mode="continue"), node("same", "action.transform", {"expression": "input"}),
              node("join", "action.merge", {"mode": "dict"}), edges=[("a", "same"), ("same", "join")])
    traces = run_graph(g)["traces"]
    assert [t["status"] for t in traces] == ["error", "ok", "ok"]   # passing the error on is no failure
    assert traces[2]["output"]["sent"] is False


def test_testing_one_step_shows_its_error(step):
    step.return_value = FAILED
    assert run_one_node(node("a"), {}, {})["error"] == "service said no"


def loop(**data):
    return graph(node("items", "action.transform", {"expression": "[1, 2, 3]"}), node("loop", "action.loop"),
                 node("send", **data), edges=[("items", "loop"), ("loop", "send", "body")])


def test_loop_tries_every_item_and_then_fails(step):
    seen = []

    def send(config, inp, *a, **k):
        seen.append(inp)
        return FAILED if inp == 2 else {"sent": True}
    step.side_effect = send
    events = []
    with pytest.raises(RuntimeError, match="1 of 3 items failed. Item 2: .*service said no") as e:
        run_graph(loop(), node_callback=events.append)
    assert seen == [1, 2, 3]
    assert (e.value.traces[-1]["node_id"], e.value.traces[-1]["input"]) == ("send", 2)
    assert events[-1]["status"] == "error"


def test_loop_step_that_may_fail(step):
    step.side_effect = lambda config, inp, *a, **k: FAILED if inp == 2 else {"sent": True}
    result = run_graph(loop(fail_mode="continue"))
    assert [r["sent"] for r in result["context"]["loop"]["loop_results"]] == [True, False, True]


def test_loop_skips_a_disabled_step(step):
    run_graph(loop(disabled=True))
    assert not step.called


@pytest.mark.parametrize("ignore", ["true", "false"])
def test_unreachable_site_is_a_result_when_errors_are_ignored(ignore, monkeypatch):
    from app.nodes import action_http_request as http
    monkeypatch.setattr(http, "_check_url_ssrf", lambda url: None)
    monkeypatch.setattr(httpx.Client, "request", mock.Mock(side_effect=httpx.ConnectError("refused")))
    monkeypatch.setattr("app.core.db.load_all_credentials", lambda *a, **k: {})
    g = graph(node("get", "action.http_request", {"url": "http://down.test", "ignore_errors": ignore}))
    if ignore == "true":
        out = run_graph(g)["results"]["get"]
        assert (out["ok"], out["error"]) == (False, "refused")
    else:
        with pytest.raises(RuntimeError, match="refused"):
            run_graph(g)


@pytest.fixture
def web(monkeypatch):
    """Sites by name: an answer, or None for a name that does not exist."""
    import socket
    from app.nodes import action_http_request as http
    sites = {}

    def look_up(host, *a):
        if sites.get(host, "") is None:
            raise socket.gaierror(-2, "Name or service not known")
        return [(socket.AF_INET, 1, 6, "", ("127.0.0.1" if host == "inside.test" else "93.184.215.14", 443))]

    monkeypatch.setattr(http.socket, "getaddrinfo", look_up)
    monkeypatch.setattr(httpx.Client, "request", lambda self, method, url, **kw: httpx.Response(
        **sites[httpx.URL(url).host], request=httpx.Request(method, url)))
    monkeypatch.setattr("app.core.db.load_all_credentials", lambda *a, **k: {})
    return sites


def check(url):
    """The example flow, for this address. Returns what was logged, or None if a step was not reached."""
    import json
    from pathlib import Path
    g = json.loads((Path(__file__).parent.parent / "app/templates/example_condition.json").read_text())["graph_data"]
    g["nodes"][1]["data"]["config"]["url"] = url
    results = run_graph(g)["results"]
    return [(results.get(n) or {}).get("logged") for n in ("ex4_n4", "ex4_n5")]


@pytest.mark.parametrize("answer, reason", [
    (None, "the site down.test cannot be found"),
    ({"status_code": 503}, "HTTP 503 Service Unavailable"),
    ({"status_code": 302, "headers": {"location": "https://gone.test/"}}, "the site gone.test cannot be found"),
])
def test_example_alerts_when_the_site_is_down(web, answer, reason):
    web.update({"down.test": answer, "gone.test": None})
    good, alert = check("https://down.test/")
    assert good is None and alert == f"Service may be down: {reason}"


def test_example_when_the_site_is_up(web):
    web["up.test"] = {"status_code": 200, "json": 1}
    good, alert = check("https://up.test/")
    assert "healthy" in good and alert is None


def test_result_of_a_redirect_can_be_saved(web):
    import json
    web.update({"old.test": {"status_code": 301, "headers": {"location": "https://new.test/"}}, "new.test": {"status_code": 200}})
    out = run_graph(graph(node("get", "action.http_request", {"url": "https://old.test/"})))
    assert out["results"]["get"]["redirects"] == ["https://old.test/"]
    json.dumps(out)


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL")
@pytest.mark.parametrize("body, status", [("fine", "succeeded"), (httpx.URL("https://a.test"), "succeeded"), ("GIF\0", "failed")])
def test_run_always_gets_a_final_status(step, db, monkeypatch, body, status):  # noqa: F811
    """The database refuses some texts, such as those with a NUL character."""
    import uuid

    from app import worker
    monkeypatch.setattr(worker, "update_run", db.update_run)
    monkeypatch.setattr(worker, "get_graph", lambda i: {"name": "f", "graph_json": json.dumps(graph(node("a")))})
    monkeypatch.setattr(worker, "_make_run_publisher", lambda t: None)
    monkeypatch.setattr(worker, "_send_run_alert", mock.Mock())
    step.side_effect, step.return_value = None, {"body": body}
    task = uuid.uuid4().hex
    with db.get_conn() as conn:
        cur = conn.cursor()
        cur.execute("INSERT INTO runs (task_id, workflow, status) VALUES (%s, 'f', 'queued')", (task,))
    try:
        worker.enqueue_graph.apply(args=[1, {}], task_id=task)
        with db.get_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT status, result FROM runs WHERE task_id=%s", (task,))
            saved, result = cur.fetchone()
        assert saved == status
        assert status == "succeeded" or "cannot be saved" in result["error"]
    finally:
        with db.get_conn() as conn:
            conn.cursor().execute("DELETE FROM runs WHERE task_id=%s", (task,))


@pytest.mark.parametrize("url", ["https://inside.test/", "http://down.test/"])
def test_address_that_is_not_allowed_is_never_ignored(web, url):
    with pytest.raises(RuntimeError, match="not allowed|only https"):
        check(url)


def test_unknown_site_fails_the_run_when_errors_count(web):
    web["down.test"] = None
    with pytest.raises(RuntimeError, match="down.test cannot be found"):
        run_graph(graph(node("get", "action.http_request", {"url": "https://down.test"})))


def test_ssh_and_s3_report_failures(monkeypatch):
    from app.nodes import action_s3, action_ssh
    from app.nodes._utils import StepError
    log = mock.Mock()
    client = mock.Mock()
    client.connect.side_effect = OSError("no route")
    monkeypatch.setattr("paramiko.SSHClient", lambda: client)
    monkeypatch.setattr(action_ssh, "_check_ssrf", lambda host, port: None)
    assert "no route" in action_ssh.run({"host": "h", "command": "ls"}, {}, {}, log)["__error"]
    monkeypatch.setattr(action_s3, "_make_client", lambda cred, timeout: client)
    for operation, call in (("put", "put_object"), ("delete", "delete_object")):
        getattr(client, call).side_effect = OSError("denied")
        with pytest.raises(StepError, match="denied"):
            action_s3.run({"credential": "c", "operation": operation, "bucket": "b", "key": "k"}, {}, {}, log, {"c": "{\"region\": \"x\"}"})


def test_failed_run_is_saved_with_its_steps(step, monkeypatch):
    from app import worker
    step.return_value = FAILED
    saved, alert = mock.Mock(), mock.Mock()
    flow = {"id": 1, "name": "f", "workspace_id": 1, "graph_json": json.dumps(graph(node("slack")))}
    monkeypatch.setattr(worker, "get_graph", lambda gid: flow)
    monkeypatch.setattr(worker, "update_run", saved)
    monkeypatch.setattr(worker, "_send_run_alert", alert)
    monkeypatch.setattr(worker, "_make_run_publisher", lambda task_id: None)
    worker.enqueue_graph.apply(args=[1, {}])
    assert saved.call_args.args[1] == "failed"
    assert [t["node_id"] for t in saved.call_args.kwargs["traces"]] == ["slack"]
    assert alert.call_args.kwargs["status"] == "failed"


@pytest.mark.parametrize("name, config", [
    ("slack", {"webhook_url": "https://hooks.slack.com/services/T0/B0/sekret", "message": "hi"}),
    ("discord", {"webhook_url": "https://discord.com/api/webhooks/1/sekret", "message": "hi"}),
    ("telegram", {"bot_token": "123:sekret", "chat_id": "1", "text": "hi"}),
])
def test_errors_do_not_show_the_secret_address(name, config, monkeypatch):
    import importlib
    step = importlib.import_module(f"app.nodes.action_{name}")
    monkeypatch.setattr(step, "_check_url_ssrf", lambda url: None, raising=False)
    monkeypatch.setattr(httpx, "post", lambda url, **k: httpx.Response(403, request=httpx.Request("POST", url)))
    log = mock.Mock()
    error = step.run(config, {}, {}, log)["__error"]
    assert "403" in error and "https://" in error
    assert "sekret" not in error + str(log.mock_calls)
