"""The Test button on the Credentials page."""
import io
import json
import re
from pathlib import Path
from unittest import mock

import httpx
import paramiko
import pytest

from app.core import credential_test
from app.core.credential_test import TESTS, check_credential
from app.nodes import action_ssh
from app.nodes._utils import StepError

HOOK = "https://hooks.slack.com/services/T0/B0/hunter2"
LOGIN = {"host": "db.example.com", "username": "u", "password": "p", "database": "d"}


def web(monkeypatch, status=200, body=None, text=None):
    sent = []

    def send(method, url, **kw):
        sent.append((method, url, kw))
        content = {"text": text} if text is not None else {"json": body or {}}
        return httpx.Response(status, request=httpx.Request(method, url), **content)

    monkeypatch.setattr(httpx, "request", send)
    monkeypatch.setattr(httpx, "post", lambda url, **kw: send("POST", url, **kw))
    monkeypatch.setattr(credential_test.action_http_request, "_check_url_ssrf", lambda url: None)
    monkeypatch.setattr(credential_test.action_llm_call, "_check_ssrf", lambda url: None)
    return sent


def test_every_type_on_the_page_has_an_answer():
    page = (Path(__file__).parent.parent / "frontend/src/pages/admin/Credentials.jsx").read_text()
    schemas = page[page.index("const CRED_SCHEMAS"):page.index("const typeColors")]
    types = set(re.findall(r"^  (\w+): +\{ label", schemas, re.M))
    assert types - set(TESTS) == {"generic", "api_key", "basic_auth"}
    groups = page[page.index("const TYPE_GROUPS"):page.index("const typeColors")]
    listed = [t for part in re.findall(r"\[([^\[\]]+)\]\]", groups) for t in re.findall(r'"(\w+)"', part)]
    assert sorted(listed) == sorted(types)   # each can be chosen for a new credential
    for type_ in types - set(TESTS):
        assert check_credential(type_, '{"key": "k"}')["ok"] is None


@pytest.mark.parametrize("type_, secret, body, message", [
    ("telegram", '{"secret": "1:a"}', {"result": {"username": "my_bot"}}, "@my_bot"),
    ("github_oauth", '{"token": "t"}', {"login": "octo"}, "octo"),
    ("openai_api", '{"secret": "sk"}', {}, "works"),
    ("notion_oauth", '{"token": "t"}', {}, "works"),
    ("gemini", '{"key": "k"}', {}, "works"),
    ("google_oauth", '{"access_token": "t"}', {}, "works"),
    ("webhook", '{"url": "https://discord.com/api/webhooks/1/a"}', {"name": "Alerts"}, "Alerts"),
])
def test_web_services(monkeypatch, type_, secret, body, message):
    web(monkeypatch, body=body)
    result = check_credential(type_, secret)
    assert result["ok"] is True and message in result["message"]
    web(monkeypatch, 401)
    assert check_credential(type_, secret)["ok"] is False


def test_slack(monkeypatch):
    sent = web(monkeypatch, 400, text="no_text")
    assert check_credential("slack", json.dumps({"webhook_url": HOOK}))["ok"] is True
    assert sent[0][2]["json"] == {}   # no message is posted
    web(monkeypatch, 404, text="no_service")
    assert check_credential("slack", json.dumps({"webhook_url": HOOK}))["ok"] is False


def test_other_webhooks_are_not_called(monkeypatch):
    sent = web(monkeypatch)
    assert check_credential("webhook", '{"url": "https://example.com/hook"}')["ok"] is None
    assert not sent


def test_errors_do_not_show_the_secret(monkeypatch):
    monkeypatch.setattr(httpx, "request", mock.Mock(side_effect=httpx.ConnectError("no route to https://api.telegram.org/bothunter2/getMe")))
    result = check_credential("telegram", "hunter2")
    assert result["ok"] is False and "hunter2" not in result["message"]


@pytest.mark.parametrize("type_, secret", [
    ("postgres", LOGIN), ("mysql", {**LOGIN, "driver": "mysql"}), ("generic", {"dsn": "postgresql://u:p@127.0.0.1/d"}),
    ("ssh", LOGIN), ("sftp", LOGIN), ("smtp", LOGIN), ("generic", {"uri": "mongodb://127.0.0.1"}), ("mongodb", {"uri": "mongodb://127.0.0.1"}),
    ("aws", {"access_key_id": "i", "secret_access_key": "k", "endpoint_url": "http://127.0.0.1"}),
])
def test_private_addresses_are_refused(type_, secret):
    result = check_credential(type_, json.dumps({**secret, "host": "127.0.0.1"} if "host" in secret else secret))
    assert result["ok"] is False and re.search("private|public", result["message"])


def test_endpoint_stays_in_the_workspace(monkeypatch):
    from fastapi import HTTPException
    from app.routers import credentials
    monkeypatch.setattr(credentials, "_require_writer", lambda request: {"id": 1})
    monkeypatch.setattr(credentials, "_resolve_workspace", lambda request, user: 7)
    find = mock.Mock(return_value=None)
    monkeypatch.setattr(credentials, "get_credential", find)
    with pytest.raises(HTTPException) as error:
        credentials.api_cred_test(3, None)
    assert error.value.status_code == 404
    find.assert_called_once_with(3, 7)


# ── SSH keys ──────────────────────────────────────────────────────────────────

def key_text(password=None):
    out = io.StringIO()
    paramiko.RSAKey.generate(2048).write_private_key(out, password=password)
    return out.getvalue()


def test_ssh_uses_the_private_key(monkeypatch):
    client = mock.Mock()
    client.connect.side_effect = OSError("stop")
    monkeypatch.setattr("paramiko.SSHClient", lambda: client)
    monkeypatch.setattr(action_ssh, "_check_ssrf", lambda host, port: None)
    secret = json.dumps({"host": "h", "username": "u", "key": key_text()})
    action_ssh.run({"credential": "c", "command": "ls"}, {}, {}, mock.Mock(), {"c": secret})
    assert isinstance(client.connect.call_args.kwargs["pkey"], paramiko.RSAKey)


def test_ssh_keys_that_do_not_work():
    assert action_ssh._private_key(key_text("pw"), "pw")
    with pytest.raises(StepError, match="passphrase"):
        action_ssh._private_key(key_text("pw"), "")
    with pytest.raises(StepError, match="cannot be read"):
        action_ssh._private_key("nonsense", "")
