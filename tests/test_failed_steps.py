"""A step that fails makes the run fail, however the step reports it."""
import json
from unittest import mock

import httpx
import pytest

from app.core.executor import run_graph, run_one_node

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
    with pytest.raises(RuntimeError, match="1 of 3 items failed. Item 2: service said no") as e:
        run_graph(loop(), node_callback=events.append)
    assert seen == [1, 2, 3]
    assert (e.value.traces[-1]["node_id"], e.value.traces[-1]["input"]) == ("send", 2)
    assert events[-1]["status"] == "error"


def test_loop_step_that_may_fail(step):
    step.side_effect = lambda config, inp, *a, **k: FAILED if inp == 2 else {"sent": True}
    result = run_graph(loop(fail_mode="continue"))
    assert [r["sent"] for r in result["context"]["loop"]["loop_results"]] == [True, False, True]


def test_loop_does_not_fail_on_the_extra_pass_after_the_last_item(step):
    step.side_effect = lambda config, inp, *a, **k: {"sent": True} if isinstance(inp, int) else FAILED
    assert run_graph(loop())["context"]["loop"]["count"] == 3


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


def test_ssh_and_s3_report_failures(monkeypatch):
    from app.nodes import action_s3, action_ssh
    log = mock.Mock()
    client = mock.Mock()
    client.connect.side_effect = OSError("no route")
    monkeypatch.setattr("paramiko.SSHClient", lambda: client)
    monkeypatch.setattr(action_ssh, "_check_ssrf", lambda host, port: None)
    assert "no route" in action_ssh.run({"host": "h", "command": "ls"}, {}, {}, log)["__error"]
    s3 = mock.Mock()
    for call in ("put_object", "delete_object"):
        getattr(s3, call).side_effect = OSError("denied")
    assert "denied" in action_s3._op_put(s3, "b", "k", {}, {}, {})["__error"]
    assert "denied" in action_s3._op_delete(s3, "b", "k", {}, {}, {})["__error"]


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
