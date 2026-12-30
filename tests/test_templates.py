"""Every template must work once its setup is filled in."""
import json
import re

import pytest

from app.core.flow_templates import fill_in, load_templates

TEMPLATES = {t["slug"]: t for t in load_templates()}
PLACEHOLDER = re.compile(r"YOUR_[A-Z_]+")

# What the outside world answers, per step type. The other steps really run.
OK = {"status": 200, "ok": True}
ANSWERS = {
    "action.http_request": {
        "daily_health_check": {"status": 500, "ok": False, "body": ""},
        "csv_to_db": {**OK, "body": 'name,note\nAnn,"says ""hi"""\nBob,it\'s\n'},
        "daily_digest_email": {**OK, "body": {"hits": [
            {"title": "One", "url": "https://one.test", "objectID": "1"}, {"title": "Ask", "objectID": "2"}]}},
        "example_loop": {**OK, "body": [{"title": "Milk", "completed": False}, {"title": "Tea", "completed": True}]},
        "example_transform": {**OK, "body": [{"email": "a@b.test"}, {"email": "c@d.test"}]},
        "example_schedule": {**OK, "body": [42, 43]},
        None: {**OK, "body": "text"},
    },
    "action.postgres": {None: {"affected": 2, "rows": []}},
    "action.github": {None: {"issues": [{"title": "Bug"}, {"title": "Idea"}]}},
    "action.google_sheets": {None: {"rows": [], "records": [], "count": 7}},
    "action.llm_call": {None: {"response": "Short.", "tokens": 5}},
    "action.notion": {None: {"id": "page-1", "url": "https://notion.test/1"}},
    "action.slack": {None: {"sent": True}},
    "action.send_email": {None: {"sent": True}},
    "trigger.email": {None: {"count": 1, "emails": [{"subject": "Hello", "from": "ann@x.test"}]}},
}
PAYLOAD = {"webhook_approval": {"status": "approved", "id": 7, "reviewer": "Ann", "requester_email": "bob@x.test"},
           "webhook_to_notion": {"title": "New form"}}


def run(slug, monkeypatch):
    """Run a filled-in template. Returns its traces and what each outside step was sent."""
    import app.nodes
    from app.core.executor import run_graph
    from app.nodes._utils import _render
    template, sent = TEMPLATES[slug], {}
    given = {s["key"]: "filled-" + s["key"].lower().replace("_", "-") for s in template["setup"]}
    graph_data, complete = fill_in(template, given)
    assert complete
    credentials = {v: "secret" for v in given.values()}
    real = app.nodes.get_handler

    def get_handler(node_type):
        if node_type not in ANSWERS:
            return real(node_type)

        def fake(config, inp, context, logger, creds=None, **kw):
            sent[node_type] = {k: _render(v, context, creds) for k, v in config.items()}
            return ANSWERS[node_type].get(slug, ANSWERS[node_type][None])
        return fake

    monkeypatch.setattr("app.nodes.get_handler", get_handler)
    monkeypatch.setattr("app.core.db.load_all_credentials", lambda *a, **k: credentials)
    return run_graph(graph_data, PAYLOAD.get(slug, {}))["traces"], sent


@pytest.mark.parametrize("slug", TEMPLATES)
def test_template_runs(slug, monkeypatch):
    traces, sent = run(slug, monkeypatch)
    assert not [(t["node_id"], t.get("error")) for t in traces if t["status"] == "error"]
    seen = json.dumps([t.get("output") for t in traces] + [sent], default=str)
    assert "__error" not in seen
    assert "{{" not in seen, "a value was not filled in"


@pytest.mark.parametrize("slug", TEMPLATES)
def test_setup_names_everything_that_must_be_filled_in(slug):
    t = TEMPLATES[slug]
    text = json.dumps(t["graph_data"])
    used = set(PLACEHOLDER.findall(text)) | set(re.findall(r'"credential": "([^"]+)"', text)) | set(re.findall(r"creds\.([\w-]+)", text))
    assert used == {s["key"] for s in t["setup"]}
    assert not (t.get("example") and t["setup"]), "examples must work without setup"
    assert not re.search(r"your-|example\.com", text)


def test_results(monkeypatch):
    def message(slug, step="action.slack", field="message"):
        with monkeypatch.context() as m:
            return run(slug, m)[1][step][field]

    assert "Health check failed" in message("daily_health_check")
    assert "Hello* from ann@x.test" in message("email_to_slack")
    assert "2 open\n• Bug\n• Idea" in message("github_issue_to_slack")
    assert message("daily_digest_email", "action.send_email", "body") == \
        "One\nhttps://one.test\n\nAsk\nhttps://news.ycombinator.com/item?id=2"
    rows = json.loads(json.loads(message("csv_to_db", "action.postgres", "params"))[0])
    assert rows == [{"name": "Ann", "note": 'says "hi"'}, {"name": "Bob", "note": "it's"}]


def test_fill_in_reports_what_is_missing():
    graph_data, complete = fill_in(TEMPLATES["daily_health_check"], {"YOUR_URL": "https://x.test", "my-slack": " "})
    assert not complete
    assert "YOUR_URL" not in json.dumps(graph_data)
    assert '"my-slack"' in json.dumps(graph_data)
    assert "YOUR_URL" in json.dumps(TEMPLATES["daily_health_check"]["graph_data"])   # the template itself is unchanged


def test_loop_example_handles_the_open_items(monkeypatch):
    traces = {t["label"]: t for t in run("example_loop", monkeypatch)[0]}
    assert (traces["Log Item"]["runs"], traces["Log Item"]["output"]) == (1, {"logged": "Todo: Milk"})
