"""The GitHub, Google Sheets and Jira steps send what is filled in in the canvas."""
import base64
import json
from json import loads
from unittest import mock

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.nodes import action_github, action_google_sheets, action_jira, action_notion, get_handler


def run(ntype, creds=None, context=None, **config):
    return get_handler(ntype)(config, {}, context or {}, mock.Mock(), creds=creds or {})


TOKEN_URL = "https://oauth2.googleapis.com/token"
KEY = rsa.generate_private_key(65537, 2048).private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


def service_account(email):
    return json.dumps({"type": "service_account", "client_email": email, "private_key": KEY, "token_uri": TOKEN_URL})


class Web:
    """Stands in for the services: records requests, and gives the answers in turn."""

    def __init__(self):
        self.calls, self.answers, self.accounts, self.sign_in = [], [], [], None

    def request(self, method, url, headers=None, json=None, params=None, content=None, **kw):
        if url == TOKEN_URL:
            claims = content.decode().split("assertion=")[1].split(".")[1]
            self.accounts.append(loads(base64.urlsafe_b64decode(claims + "=="))["iss"])
            return self.sign_in or httpx.Response(200, json={"access_token": "google", "expires_in": 3600})
        self.calls.append(mock.Mock(method=method, url=url, headers=headers, json=json, params=params))
        return self.answers.pop(0) if self.answers else httpx.Response(200, json={})

    @property
    def last(self):
        return self.calls[-1]


@pytest.fixture
def web(monkeypatch):
    web = Web()
    for module in (action_github, action_google_sheets, action_notion, action_jira):
        monkeypatch.setattr(module, "_check_url_ssrf", lambda url: None)
    monkeypatch.setattr(httpx, "request", web.request)
    monkeypatch.setattr(action_jira, "_jira_request", lambda base, email, token, method, path, payload=None, params=None:
                        (200, web.request(method, path, json=payload, params=params).json()))
    return web


# ── GitHub ────────────────────────────────────────────────────────────────────
def github(**config):
    return run("action.github", {"api": '{"key": "ghp"}', "oauth": '{"token": "ghp"}', "text": "ghp"},
               **{"credential": "api", "owner": "me", "repo": "app", **config})


API = "https://api.github.com/repos/me/app"


@pytest.mark.parametrize("credential", ["api", "oauth", "text"])
def test_github_credential(web, credential):
    github(credential=credential)
    assert web.last.headers["Authorization"] == "token ghp"
    github(credential=credential, token="typed")
    assert web.last.headers["Authorization"] == "token typed"


@pytest.mark.parametrize("config, method, url, params, sent", [
    ({"action": "get_repo"}, "GET", API, None, None),
    ({"action": "get_repo", "owner": "", "repo": "me/app"}, "GET", API, None, None),
    ({"action": "get_issue", "issue_number": "#4"}, "GET", f"{API}/issues/4", None, None),
    ({"action": "get_issue", "number": "4"}, "GET", f"{API}/issues/4", None, None),
    ({"action": "close_issue", "issue_number": "4"}, "PATCH", f"{API}/issues/4", None, {"state": "closed"}),
    ({"action": "add_comment", "issue_number": "4", "body": "Hi"}, "POST", f"{API}/issues/4/comments", None, {"body": "Hi"}),
    ({"action": "create_issue", "title": "T", "labels": "a, b,"}, "POST", f"{API}/issues", None, {"title": "T", "body": "", "labels": ["a", "b"]}),
    ({"action": "list_commits"}, "GET", f"{API}/commits", {"per_page": 20}, None),
    ({"action": "list_commits", "ref": "dev"}, "GET", f"{API}/commits", {"per_page": 20, "sha": "dev"}, None),
    ({"action": "get_file", "path": "a.md", "ref": "v1"}, "GET", f"{API}/contents/a.md", {"ref": "v1"}, None),
    ({"action": "create_release", "tag": "v1", "title": "First"}, "POST", f"{API}/releases", None, {"tag_name": "v1", "name": "First", "body": "", "draft": False}),
    ({"action": "create_release", "title": "v1"}, "POST", f"{API}/releases", None, {"tag_name": "v1", "name": "v1", "body": "", "draft": False}),
])
def test_github_request(web, config, method, url, params, sent):
    github(**config)
    assert (web.last.method, web.last.url, web.last.params, web.last.json) == (method, url, params, sent)


def test_github_creates_once_and_follows_a_moved_repository(web):
    web.answers = [httpx.Response(201, json={"number": 1}, headers={"location": f"{API}/issues/1"})]
    assert github(action="create_issue", title="T") == {"number": 1}
    assert len(web.calls) == 1
    web.answers = [httpx.Response(301, headers={"location": "/repositories/5"}), httpx.Response(200, json={"id": 5})]
    assert github() == {"id": 5}
    assert web.last.url == "https://api.github.com/repositories/5"
    web.answers = [httpx.Response(302, headers={"location": "https://other.example.org/x"})]
    with pytest.raises(RuntimeError, match="another site"):
        github()


@pytest.mark.parametrize("config, reason", [
    ({"owner": ""}, "Owner is empty"), ({"action": "get_issue", "issue_number": "x"}, "must be a number"),
    ({"action": "get_issue"}, "issue number required"), ({"credential": "nope"}, 'no credential "nope"'),
])
def test_github_mistakes(web, config, reason):
    with pytest.raises((RuntimeError, ValueError), match=reason):
        github(**config)
    assert not web.calls


def test_github_error_says_why(web):
    web.answers = [httpx.Response(422, json={"message": "Validation Failed", "errors": [{"field": "tag_name", "code": "already_exists"}]})]
    with pytest.raises(RuntimeError, match="GitHub answered 422: Validation Failed; tag_name already_exists"):
        github(action="create_release", tag="v1")


def test_notion_takes_an_api_key():
    with mock.patch.object(action_notion, "_chosen_token", side_effect=RuntimeError("asked")) as token:
        with pytest.raises(RuntimeError, match="asked"):
            run("action.notion", credential="n")
    assert token.call_args.args[1] == "token"


# ── Google Sheets ─────────────────────────────────────────────────────────────
def sheets(**config):
    return run("action.google_sheets", {"sa": service_account("from credential")}, {"in": {"rows": [["Ann", None], ["it's", 2]]}},
               **{"credential": "sa", "spreadsheet_id": "S", "range": "My sheet!A1:B9", **config})


ROWS = {"values": [["Name", "Age"], ["Ann", "30"], ["Bob"]], "range": "R"}


def test_sheets_account(web):
    sheets()
    sheets(service_account_json=service_account("typed"))
    assert web.accounts == ["from credential", "typed"]
    assert web.last.headers["Authorization"] == "Bearer google"
    assert web.last.url == "https://sheets.googleapis.com/v4/spreadsheets/S/values/My%20sheet%21A1%3AB9"


@pytest.mark.parametrize("header", ["", "true"])
def test_sheets_with_header(web, header):
    web.answers = [httpx.Response(200, json=ROWS)]
    result = sheets(header_row=header)
    assert result["records"] == [{"Name": "Ann", "Age": "30"}, {"Name": "Bob", "Age": ""}]
    assert result["count"] == 2


def test_sheets_without_header(web):
    web.answers = [httpx.Response(200, json=ROWS)]
    assert sheets(header_row="false") == {"rows": ROWS["values"], "count": 3, "range": "R"}


@pytest.mark.parametrize("field, rows, sent", [
    ("rows_json", '[["Ann", 30]]', [["Ann", 30]]), ("values_json", '[["Ann", 30]]', [["Ann", 30]]),
    ("rows_json", "{{in.rows}}", [["Ann", None], ["it's", 2]]),
])
def test_sheets_write(web, field, rows, sent):
    sheets(action="write_range", **{field: rows})
    assert (web.last.method, web.last.json["values"], web.last.params) == ("PUT", sent, {"valueInputOption": "USER_ENTERED"})
    sheets(action="append_rows", **{field: rows})
    assert web.last.method == "POST" and web.last.url.endswith(":append") and web.last.json["values"] == sent


@pytest.mark.parametrize("rows, reason", [("", "is empty"), ("[1, 2]", "list of rows"), ("{", "not valid JSON")])
def test_sheets_mistakes(web, rows, reason):
    with pytest.raises(RuntimeError, match=reason):
        sheets(action="append_rows", rows_json=rows)
    assert not web.calls


def test_sheets_account_that_does_not_work(web):
    web.sign_in = httpx.Response(400, json={"error": "invalid_grant", "error_description": "account not found"})
    with pytest.raises(RuntimeError, match="does not accept the service account.*account not found"):
        sheets()
    with pytest.raises(RuntimeError, match="not a valid Google service account"):
        sheets(service_account_json='{"client_email": "x"}')
    assert not web.calls


def test_sheets_error_says_why(web):
    web.answers = [httpx.Response(403, json={"error": {"message": "The caller does not have permission"}})]
    with pytest.raises(RuntimeError, match="answered 403: The caller does not have permission"):
        sheets()


# ── Jira ──────────────────────────────────────────────────────────────────────
def jira(**config):
    cred = json.dumps({"base_url": "https://x.example.org", "email": "a@example.org", "api_token": "t"})
    return run("action.jira", {"j": cred}, credential="j", **config)


def test_jira_search(web):
    issue = {"id": "1", "key": "P-1", "fields": {"summary": "S"}}
    web.answers = [httpx.Response(200, json={"issues": [issue] * 100, "nextPageToken": "n"}),
                   httpx.Response(200, json={"issues": [issue] * 20, "nextPageToken": "m"})]
    result = jira(operation="search", jql="project = P", fields_return="summary, labels", max_results="120", fields='{"a": 1}')
    assert (result["count"], result["has_more"], result["issue"]["summary"]) == (120, True, "S")
    assert web.calls[0].url == "/rest/api/3/search/jql"
    assert web.calls[0].json == {"jql": "project = P", "maxResults": 100, "fields": ["summary", "labels"]}
    assert web.calls[1].json["maxResults"] == 20 and web.calls[1].json["nextPageToken"] == "n"


def test_jira_assignee(web):
    def assignee(who, *users):
        web.answers = [httpx.Response(200, json=list(users))] if users else []
        jira(operation="create-issue", project_key="P", summary="S", assignee=who)
        return web.last.json["fields"]["assignee"]
    ann, hidden = {"accountId": "1", "emailAddress": "ann@example.org"}, {"accountId": "2"}
    assert assignee("712020:abc") == {"id": "712020:abc"}
    assert assignee("Ann@example.org", hidden, ann) == {"id": "1"}
    assert assignee("bob@example.org", hidden) == {"id": "2"}
    with pytest.raises(RuntimeError, match="no single account for bob"):
        assignee("bob@example.org", ann)


@pytest.mark.parametrize("config, reason", [
    ({"operation": "search"}, "JQL query is empty"), ({"operation": "get-issue"}, "Issue key is empty"),
    ({"operation": "search", "jql": "x", "max_results": "many"}, "Max results must be a number"),
    ({"operation": "update-issue", "issue_key": "P-1"}, "Fields is empty"),
    ({"operation": "transition-issue", "issue_key": "P-1"}, "Transition ID is empty"),
])
def test_jira_mistakes(web, config, reason):
    with pytest.raises(RuntimeError, match=reason):
        jira(**config)
    assert not web.calls
