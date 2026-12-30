"""Calling another flow, and the HubSpot step."""
import json
from unittest import mock

import httpx
import pytest
from fastapi import HTTPException

from app.core.executor import run_graph, run_one_node
from app.nodes import action_hubspot, get_handler
from app.routers.graphs import _check_sub_flows


def node(nid, ntype, **config):
    return {"id": nid, "type": ntype, "data": {"label": nid, "config": config}}


def graph(*nodes, edges=None):
    pairs = edges or [(a["id"], b["id"], None) for a, b in zip(nodes, nodes[1:])]
    return {"nodes": list(nodes), "edges": [{"id": f"{a}-{b}", "source": a, "target": b, "sourceHandle": h} for a, b, h in pairs]}


START = node("start", "trigger.manual")
GREET = graph(START, node("greet", "action.transform", expression="{'text': 'Hi ' + input['name']}"))


@pytest.fixture
def flows(monkeypatch):
    """Flows by ID; the credentials loaded are those of the workspace asked for."""
    flows = {}

    def add(fid, data, workspace_id=1, enabled=True):
        flows[fid] = {"id": fid, "name": f"flow {fid}", "slug": f"flow-{fid}", "workspace_id": workspace_id,
                      "enabled": enabled, "graph_json": json.dumps(data)}

    monkeypatch.setattr("app.core.db.get_graph", flows.get)
    monkeypatch.setattr("app.core.db.get_graph_by_slug", lambda slug, workspace_id=None: next(
        (f for f in flows.values() if f["slug"] == slug and workspace_id in (None, f["workspace_id"])), None))
    monkeypatch.setattr("app.core.db.load_all_credentials", lambda workspace_id=None: {"key": f"secret of {workspace_id}"})
    return add


def call(target, payload="", after="{{input.text}} {{call.greet.text}}", workspace_id=1, **extra):
    data = graph(START, node("call", "action.call_graph", graph_id=target, payload=payload), node("log", "action.log", message=after))
    return run_graph({**data, **extra}, {"name": "Ann"}, workspace_id=workspace_id)["results"]


@pytest.mark.parametrize("target", ["7", 7, "flow-7"])
@pytest.mark.parametrize("parallel", [False, True])
def test_output_of_a_sub_flow(flows, target, parallel):
    flows(7, GREET)
    results = call(target, parallel=parallel)
    assert results["log"]["logged"] == "Hi Ann Hi Ann"
    assert set(results["call"]) == {"start", "greet", "text"}


def test_payload_replaces_input(flows):
    flows(7, GREET)
    assert call("7", '{"name": "Bob"}')["call"]["text"] == "Hi Bob"


def test_last_step_is_the_branch_that_ran(flows):
    flows(7, graph(START, node("if", "action.condition", expression="input['name'] == 'Ann'"),
                   node("yes", "action.transform", expression="{'text': 'yes'}"),
                   node("no", "action.transform", expression="{'text': 'no'}"),
                   edges=[("start", "if", None), ("if", "yes", "true"), ("if", "no", "false")]))
    assert call("7", after="{{input.text}}")["log"]["logged"] == "yes"


def test_sub_flow_in_a_loop(flows):
    flows(7, GREET)
    data = graph(START, node("loop", "action.loop", field="people"), node("call", "action.call_graph", graph_id="7"),
                 edges=[("start", "loop", None), ("loop", "call", "body")])
    r = run_graph(data, {"people": [{"name": "Ann"}, {"name": "Bob"}]}, workspace_id=1)
    assert [i["text"] for i in r["results"]["loop"]["loop_results"]] == ["Hi Ann", "Hi Bob"]


@pytest.mark.parametrize("target", ["7", "flow-7"])
@pytest.mark.parametrize("workspace_id", [1, None])
def test_flow_of_another_workspace_is_not_found(flows, target, workspace_id):
    flows(7, GREET, workspace_id=2)
    with pytest.raises(RuntimeError, match=f'There is no flow with the ID "{target}" in this workspace'):
        call(target, workspace_id=workspace_id)


def test_every_level_keeps_the_workspace(flows):
    leaf = graph(START, node("greet", "action.transform", expression="{'text': '{{creds.key}}'}"))
    flows(8, leaf)
    flows(7, graph(START, node("greet", "action.call_graph", graph_id="8")))
    assert call("7")["call"]["text"] == "secret of 1"
    step = node("call", "action.call_graph", graph_id="7")
    assert run_one_node(step, {}, {}, workspace_id=1)["output"]["text"] == "secret of 1"
    assert "no flow with the ID" in run_one_node(step, {}, {}, workspace_id=2)["error"]


def test_sub_flow_that_cannot_run(flows):
    flows(7, GREET, enabled=False)
    with pytest.raises(RuntimeError, match='"flow 7" is switched off'):
        call("7")
    with pytest.raises(RuntimeError, match="Flow ID is empty"):
        call("")
    flows(7, graph(START, node("x", "action.log", message="{{start.nme}}")))
    with pytest.raises(RuntimeError, match='The flow "flow 7" failed: .*cannot be filled in'):
        call("7")
    flows(7, graph(START, node("x", "action.call_graph", graph_id="7")))
    with pytest.raises(RuntimeError, match="nesting depth"):
        call("7")


def test_who_may_add_a_sub_flow(monkeypatch):
    monkeypatch.setattr("app.routers.graphs._may_run_flow", lambda user, graph_id: graph_id == 5)
    viewer, admin = {"id": 3, "role": "viewer"}, {"id": 1, "role": "admin"}
    calls = lambda target: graph(START, node("c", "action.call_graph", graph_id=target))   # noqa: E731
    _check_sub_flows(admin, calls("7"), "{}")
    _check_sub_flows(viewer, calls("5"), "{}")
    _check_sub_flows(viewer, calls("7"), json.dumps(calls("7")))   # already there
    for target in ("7", "flow-5", "{{input.id}}"):
        with pytest.raises(HTTPException):
            _check_sub_flows(viewer, calls(target), json.dumps(calls("5")))


@pytest.fixture
def hubspot(monkeypatch):
    request = mock.Mock(return_value=httpx.Response(200, json={"id": "1", "properties": {"email": "a@example.org"}}))
    monkeypatch.setattr(action_hubspot, "_check_url_ssrf", lambda url: None)
    monkeypatch.setattr(action_hubspot.httpx, "request", request)
    return request


CREDS = {"plain": "pat-1", "oauth": '{"access_token": "pat-1"}', "api": '{"key": "pat-1"}', "empty": '{"x": 1}', "token": "old"}


def hub(creds=CREDS, **config):
    return get_handler("action.hubspot")({"operation": "get_contact", "object_id": "9", **config}, {}, {}, mock.Mock(), creds=creds)


@pytest.mark.parametrize("config, token", [
    ({"credential": "plain"}, "pat-1"), ({"credential": "oauth"}, "pat-1"), ({"credential": "api"}, "pat-1"),
    ({"credential": "plain", "access_token": "typed"}, "typed"), ({}, "old"),
])
def test_hubspot_uses_the_chosen_credential(hubspot, config, token):
    assert hub(**config)["object"]["email"] == "a@example.org"
    assert hubspot.call_args.kwargs["headers"]["Authorization"] == f"Bearer {token}"


@pytest.mark.parametrize("config, reason", [
    ({"credential": "nope"}, 'no credential "nope"'), ({"credential": "empty"}, "holds no access token"),
    ({"credential": "plain", "object_id": ""}, "Object ID is empty"), ({"creds": {}}, "needs a credential"),
])
def test_hubspot_mistakes(hubspot, config, reason):
    with pytest.raises(RuntimeError, match=reason):
        hub(**config)
    assert not hubspot.called


def test_hubspot_error_fails(hubspot):
    hubspot.return_value = httpx.Response(401, json={"message": "expired token"})
    with pytest.raises(RuntimeError, match="HubSpot answered 401: expired token"):
        hub(credential="plain")
    hubspot.side_effect = httpx.ConnectError("no route")
    with pytest.raises(RuntimeError, match="could not be reached"):
        hub(credential="plain")


def test_hubspot_associate(hubspot):
    hubspot.return_value = httpx.Response(200)
    hub(credential="plain", operation="associate", from_type="contacts", from_id="1", to_type="deals", to_id="2")
    method, url = hubspot.call_args.args
    assert (method, url) == ("PUT", "https://api.hubapi.com/crm/v4/objects/contacts/1/associations/default/deals/2")
