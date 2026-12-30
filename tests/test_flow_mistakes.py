"""A mistake in a flow makes it fail, with a message that says what to correct."""
from unittest import mock

import pytest

from app.core.executor import run_graph, run_one_node
from app.nodes import get_handler


@pytest.fixture(autouse=True)
def no_credentials(monkeypatch):
    monkeypatch.setattr("app.core.db.load_all_credentials", lambda *a, **k: {})


def node(nid, ntype, **config):
    return {"id": nid, "type": ntype, "data": {"label": nid, "config": config}}


def run(*nodes, payload=None, **graph):
    """Run steps in a row."""
    edges = [{"id": str(i), "source": a["id"], "target": b["id"]} for i, (a, b) in enumerate(zip(nodes, nodes[1:]))]
    return run_graph({"nodes": list(nodes), "edges": edges, **graph}, payload or {})


START = node("start", "trigger.manual")


def step(ntype, inp=None, **config):
    return get_handler(ntype)(config, inp if inp is not None else {}, {}, mock.Mock(), creds={})


def test_unfilled_placeholder_fails_the_run_at_that_step():
    with pytest.raises(RuntimeError, match=r'\[log\].*{{start.nme}} cannot be filled in: "start" has no "nme"; it has: name') as e:
        run(START, node("log", "action.log", message="Hi {{start.nme}}"), payload={"name": "Ann"})
    assert [t["status"] for t in e.value.traces] == ["ok", "error"]


def test_input_is_what_the_step_receives():
    r = run(START, node("double", "action.transform", expression="{'n': input['n'] * 2}"),
            node("log", "action.log", message="{{input.n}} {{upstream.n}} {{start.n}}"), payload={"n": 2})
    assert r["results"]["log"]["logged"] == "4 4 2"
    assert "__input__" not in r["context"]


def test_a_step_called_input_keeps_its_name():
    first = node("input", "action.transform", expression="{'n': 1}")
    r = run(first, node("two", "action.transform", expression="{'n': 2}"), node("log", "action.log", message="{{input.n}}"))
    assert r["results"]["log"]["logged"] == "1"


def test_testing_one_step_fills_in_the_step_before_it():
    n = node("log", "action.log", message="{{start.name}}")
    result = run_one_node(n, {"name": "Ann"}, {"start": {"name": "Ann"}})
    assert result["output"]["logged"] == "Ann"
    assert "cannot be filled in" in run_one_node(n, {}, {})["error"]


def test_variable_is_kept_when_steps_run_at_the_same_time():
    nodes = [START, node("v", "action.set_variable", key="colour", value="red"), node("w", "action.log", message="x"),
             node("log", "action.log", message="{{colour}}")]
    edges = [{"id": f"{a}{b}", "source": a, "target": b} for a, b in (("start", "v"), ("start", "w"), ("v", "log"), ("w", "log"))]
    assert run_graph({"nodes": nodes, "edges": edges, "parallel": True})["results"]["log"]["logged"] == "red"


@pytest.mark.parametrize("expression", ["item.", "open('x')", "item['b'] > 1", "nope"])
def test_invalid_filter(expression):
    with pytest.raises(RuntimeError, match="The filter does not work for item 1"):
        step("action.filter", [{"a": 1}], expression=expression)


@pytest.mark.parametrize("ntype", ["action.filter", "action.loop"])
def test_list_field_that_does_not_exist(ntype):
    with pytest.raises(RuntimeError, match='The input has no field "itms"; it has: items'):
        step(ntype, {"items": [1, 2]}, field="itms")
    assert step(ntype, {"body": {"items": [1, 2]}}, field="body.items")["count"] == 2


@pytest.mark.parametrize("ntype, config, name", [
    ("action.switch", {"value": "1", "cases": "[{]"}, "Cases"),
    ("action.call_graph", {"target_graph_id": "x", "payload": "{a}"}, "Payload"),
    ("action.http_request", {"url": "https://example.org", "headers_json": "{a}"}, "Headers"),
    ("action.http_request", {"url": "https://example.org", "form_json": "[1]"}, "Form data"),
])
def test_setting_with_broken_json(ntype, config, name, monkeypatch):
    monkeypatch.setattr("app.nodes.action_http_request._check_url_ssrf", lambda url: None)
    with pytest.raises(RuntimeError, match=name):
        step(ntype, **config)


@pytest.mark.parametrize("module", ["action_postgres", "action_mysql"])
def test_query_parameters(module):
    import importlib
    params = importlib.import_module(f"app.nodes.{module}")._normalize_params
    ctx = {"a": {"name": "Ann"}}
    assert params("", ctx, {}) == []
    assert params('["{{a.name}}", 5]', ctx, {}) == ["Ann", 5]
    assert params("5", ctx, {}) == [5]
    with pytest.raises(RuntimeError, match="Params is not valid JSON"):
        params("{{a.name}}", ctx, {})


def test_csv_of_a_field():
    rows = [{"a": "1"}, {"a": "it's"}]
    for field in ("rows", "{{input.rows}}"):
        r = run(START, node("csv", "action.csv", operation="generate", field=field), payload={"rows": rows})
        assert r["results"]["csv"]["count"] == 2
    with pytest.raises(RuntimeError, match="Field is not valid JSON"):
        run(START, node("csv", "action.csv", operation="generate", field="nope"), payload={"rows": rows})


def mailbox(monkeypatch):
    from app.nodes import trigger_email
    conn = mock.Mock()
    conn.search.return_value = ("OK", [b"1 2"])
    conn.fetch.side_effect = lambda uid, what: ("OK", [(b"", b"Subject: mail " + uid + b"\r\n\r\nhi")])
    conn.select.return_value = ("OK", [b"2"])
    for name in ("IMAP4_SSL", "IMAP4"):
        monkeypatch.setattr(trigger_email.imaplib, name, lambda *a, **k: conn)
    return conn


def read_mail(expression):
    creds = {"box": '{"host": "imap.example.org", "username": "u", "password": "p"}'}
    return get_handler("trigger.email")({"credential": "box", "mark_read": "true", "filter_expression": expression},
                                        {}, {}, mock.Mock(), creds=creds)


def test_email_filter_that_fails_leaves_the_mail_unread(monkeypatch):
    conn = mailbox(monkeypatch)
    with pytest.raises(RuntimeError, match='The filter does not work for email "mail 1"'):
        read_mail("email['nope']")
    assert not conn.store.called
    assert all("PEEK" in c.args[1] for c in conn.fetch.call_args_list)
    assert read_mail("'2' in email['subject']")["count"] == 1
    assert conn.store.call_count == 2
