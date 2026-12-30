"""The settings of the Webhook Trigger step apply to calls to a flow's webhook address."""
import hashlib
import hmac
import json
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.routers.webhooks as webhooks

BODY = b'{"a": 1}'


def step(node_id="hook", disabled=False, **config):
    return {"id": node_id, "type": "trigger.webhook", "data": {"disabled": disabled, "config": config}}


def signed(secret, body=BODY):
    return {"X-Hub-Signature-256": "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()}


@pytest.fixture
def call():
    """call(steps, headers) -> status and whether the flow was started."""
    app = FastAPI()
    app.include_router(webhooks.router)
    app.state.limiter = webhooks.limiter
    webhooks.limiter.enabled = False

    def _call(nodes, headers=None, method="POST"):
        # A row as the database gives it: the steps are text in graph_json
        text = nodes if isinstance(nodes, str) else json.dumps({"nodes": nodes})
        row = {"id": 1, "name": "f", "enabled": True, "workspace_id": 1, "graph_json": text}
        with patch.object(webhooks, "get_graph_by_token", return_value=row), \
                patch.object(webhooks, "_check_webhook_rate", return_value=(True, 60, 60)), \
                patch.object(webhooks, "dispatch_graph", return_value="t") as start:
            r = TestClient(app).request(method, "/webhook/tok", content=BODY, headers=headers or {})
        assert start.called == (method == "POST" and r.status_code == 200)
        return r

    yield _call
    webhooks.limiter.enabled = True


def test_secret(call):
    nodes = [step(secret="s3cret")]
    assert call(nodes).status_code == 401
    assert call(nodes, signed("other")).status_code == 401
    assert call(nodes, signed("s3cret", b"changed")).status_code == 401
    assert call(nodes, signed("s3cret")).status_code == 200


def test_allowed_origins(call):
    nodes = [step(allowed_origins="https://a.example\nhttps://b.example")]
    assert call(nodes, {"Origin": "https://evil.example"}).status_code == 403
    r = call(nodes, {"Origin": "https://b.example"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "https://b.example"
    assert call(nodes).status_code == 200   # not a browser
    preflight = call(nodes, {"Origin": "https://evil.example"}, "OPTIONS")
    assert preflight.headers["access-control-allow-origin"] == "null"


def test_disabled_step(call):
    r = call([step(disabled=True)])
    assert r.status_code == 403 and "disabled" in r.json()["detail"]
    # The settings are those of the step that is on
    nodes = [step("a", disabled=True), step("b", secret="s3cret")]
    assert call(nodes).status_code == 401
    assert call(nodes, signed("s3cret")).status_code == 200


def test_without_settings_or_step(call):
    assert call([step()]).status_code == 200
    assert call([step(secret=None, allowed_origins=None)]).status_code == 200
    assert call([{"id": "a", "type": "trigger.manual", "data": {}}]).status_code == 200


@pytest.mark.parametrize("text", ["not json", "[]", '{"nodes": ["x"]}'])
def test_unreadable_flow_is_refused(call, text):
    assert call(text).status_code == 500
