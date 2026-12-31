"""The Answer Webhook step decides what the caller of a webhook gets back."""
import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest
import redis.asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.routers.webhooks as webhooks
from app.core import webhook_answer

QUEUED = {"queued": True, "task_id": "t", "graph": "f"}


def call(answer, task_id="t", disabled=False, config=None):
    app = FastAPI()
    app.include_router(webhooks.router)
    app.state.limiter = webhooks.limiter
    nodes = [{"type": "trigger.webhook", "data": {"config": config or {}}},
             {"type": "action.webhook_response", "data": {"disabled": disabled}}]
    row = {"id": 1, "name": "f", "enabled": True, "workspace_id": 1, "graph_json": json.dumps({"nodes": nodes})}
    with patch.object(webhooks, "get_graph_by_token", return_value=row), \
            patch.object(webhooks, "_check_webhook_rate", return_value=(True, 60, 60)), \
            patch.object(webhooks.limiter, "enabled", False), \
            patch.object(webhooks, "dispatch_graph", return_value=task_id), \
            patch.object(webhooks, "wait_for_answer", AsyncMock(return_value=answer)) as wait:
        r = TestClient(app).post("/webhook/tok", content=b"{}", headers={"Origin": "https://a.example"})
    return r, wait.called


def test_answer():
    r, _ = call({"status": 201, "type": "json", "body": {"a": "é"}}, config={"allowed_origins": "https://a.example"})
    assert (r.status_code, r.json()) == (201, {"a": "é"})
    assert r.headers["access-control-allow-origin"] == "https://a.example"
    r, _ = call({"status": 200, "type": "text", "body": "<script>x</script>"})
    assert r.headers["content-type"].startswith("text/plain") and r.headers["x-content-type-options"] == "nosniff"
    r, _ = call({"status": 204, "type": "json", "body": {"a": 1}})
    assert r.status_code == 204 and not r.content


def test_failed_run_says_no_more_than_that():
    r, _ = call({"failed": True})
    assert r.status_code == 500 and r.json() == {"error": "The flow failed", "task_id": "t"}
    assert call({"__truncated": True, "__size": 9})[0].status_code == 500


def test_without_an_answer_the_run_is_confirmed():
    assert call(None)[0].json() == QUEUED
    r, waited = call(None, disabled=True)
    assert r.json() == QUEUED and not waited
    assert not call(None, task_id="inline-api-1")[1]


class Stream:
    """Stands in for Redis: gives one batch of events per question."""
    def __init__(self, *batches):
        self.batches, self.closed, self.asked = list(batches), False, []

    async def xread(self, streams, block):
        self.asked.append(streams)
        if not self.batches:
            await asyncio.sleep(1)
            return []
        n = len(self.asked)
        return [(b"s", [(f"{n}-{i}".encode(), {b"event": json.dumps(e).encode()})
                        for i, e in enumerate(self.batches.pop(0))])]

    async def aclose(self):
        self.closed = True


def done(node_type="action.webhook_response", status="ok", output="A"):
    return {"type": "node_done", "node_type": node_type, "status": status, "output": output}


@pytest.mark.parametrize("batches, answer", [
    ([[done("action.log")], [done(), {"type": "run_done", "status": "succeeded"}]], "A"),
    ([[done(), {"type": "run_done", "status": "failed"}]], "A"),   # fails after it has answered
    ([[done(status="error")], [{"type": "run_done", "status": "failed"}]], {"failed": True}),
    ([[{"type": "run_done", "status": "succeeded"}]], None),   # took another path
    ([[{"type": "run_done", "status": "retrying"}]], None),
    ([], None),   # too slow
])
def test_waiting(monkeypatch, batches, answer):
    stream = Stream(*batches)
    monkeypatch.setattr(redis.asyncio, "from_url", lambda *a, **k: stream)
    assert asyncio.run(webhook_answer.wait_for_answer("t", longest=0.05)) == answer
    assert stream.closed
    if len(batches) > 1:
        assert stream.asked[1] == {"run:t:stream": b"1-0"}   # goes on where it was


def test_redis_goes_away(monkeypatch):
    stream = Stream()
    stream.xread = AsyncMock(side_effect=redis.exceptions.ConnectionError("gone"))
    monkeypatch.setattr(redis.asyncio, "from_url", lambda *a, **k: stream)
    assert asyncio.run(webhook_answer.wait_for_answer("t")) is None
