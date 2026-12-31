"""Signing up starts with a link by email, and gives an account that sees nothing yet."""
import datetime as dt
import types

import pytest
from fastapi.testclient import TestClient

from app import email as mail
from app.auth import hash_token
from app.core import settings
from app.main import app
from app.routers import auth
from app.routers._rate_limit import limiter

GRAPH = {"id": 7, "name": "Orders", "workspace_id": 3}


@pytest.fixture
def site(monkeypatch):
    """An install where signing up is open, with its data in memory."""
    s = types.SimpleNamespace(users=[{"id": 1, "username": "Boss", "email": "boss@x.example", "role": "owner"}],
                              links={}, mails=[], members=[], flows=[], sessions=[], mail_works=True)

    def create_user(username, email, password_hash, role):
        s.users.append({"id": len(s.users) + 1, "username": username, "email": email, "role": role})
        return s.users[-1]

    def create_invite(token_hash, email, graph_id, role, invited_by, expires_at):
        s.links[token_hash] = {"email": email, "graph_id": graph_id, "role": role, "expires_at": expires_at,
                               "graph_name": GRAPH["name"] if graph_id else None}

    def send(to, link):
        s.mails.append((to, link))
        return s.mail_works

    for name, value in {
        "users_exist": lambda: bool(s.users),
        "get_user_by_email": lambda e: next((u for u in s.users if u["email"] == e), None),
        "username_taken": lambda n: any(u["username"].lower() == n.lower() for u in s.users),
        "create_user": create_user,
        "create_invite_token": create_invite,
        "get_invite_by_hash": s.links.get,
        "consume_invite_token": lambda h: s.links.pop(h, None) is not None,
        "signup_link_expiry": lambda e: max((i["expires_at"] for i in s.links.values()
                                             if i["email"] == e and i["graph_id"] is None), default=None),
        "add_workspace_viewer": lambda w, u: s.members.append((w, u)),
        "get_graph": lambda g: GRAPH if g == GRAPH["id"] else None,
        "get_default_workspace": lambda: {"id": 1},
        "set_flow_permission": lambda u, g, r: s.flows.append((u, g, r)),
        "create_session": lambda u, h: s.sessions.append(u),
        "log_audit": lambda *a, **k: None,
    }.items():
        monkeypatch.setattr(auth, name, value)
    monkeypatch.setattr("app.core.db.users_exist", lambda: bool(s.users))
    monkeypatch.setattr("app.auth.get_current_user", lambda request: None)
    monkeypatch.setattr(mail, "send_signup_link", send)
    monkeypatch.setattr(limiter, "enabled", False)
    for name, value in (("ALLOW_SIGNUP", "true"), ("AGENTMAIL_API_KEY", "k"), ("AGENTMAIL_FROM", "a@x.example")):
        monkeypatch.setenv(name, value)
    s.http = TestClient(app, follow_redirects=False)
    s.ask = lambda e="new@x.example": s.http.post("/api/auth/signup", json={"email": e})
    s.join = lambda token, username="newbie", password="password1": s.http.post(
        "/api/invite/signup", json={"token": token, "username": username, "password": password})
    return s


def invite(site, email="new@x.example", graph_id=7):
    auth.create_invite_token(hash_token("tok"), email, graph_id, "runner", 1,
                             dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=7))
    return "tok"


def test_sign_up(site):
    assert site.ask(" New@X.example ").status_code == 200
    (to, link), = site.mails
    token = link.split("/invite/accept?token=")[1]
    assert to == "new@x.example"
    for _ in range(2):   # opening the link does not use it up
        about = site.http.get("/api/invite/accept", params={"token": token}).json()
        assert about["needs_signup"] and about["email"] == to and about["graph_name"] is None
    answer = site.join(token)
    assert answer.status_code == 200 and answer.cookies
    assert site.users[-1]["role"] == "viewer" and site.sessions == [2]
    assert site.members == [(1, 2)] and site.flows == []
    assert site.join(token, "again").status_code == 400


@pytest.mark.parametrize("name,value", [("ALLOW_SIGNUP", ""), ("ALLOW_SIGNUP", "false"), ("ALLOW_SIGNUP", "yes"),
                                        ("AGENTMAIL_API_KEY", ""), ("AGENTMAIL_FROM", "")])
def test_closed(site, monkeypatch, name, value):
    site.ask()
    token = site.mails.pop()[1].split("token=")[1]
    monkeypatch.setenv(name, value)
    assert site.ask("other@x.example").status_code == 403 and site.mails == []
    assert site.http.get("/signup").headers["location"] == "/login"
    assert site.http.get("/api/auth/status").json()["allow_signup"] is False
    # Links sent before it was closed do not work either; invites do
    assert site.http.get("/api/invite/accept", params={"token": token}).status_code == 403
    assert site.join(token).status_code == 403 and len(site.users) == 1
    assert site.join(invite(site)).status_code == 200


def test_not_before_the_owner_exists(site):
    site.users.clear()
    assert site.ask().status_code == 403
    assert site.http.get("/signup").status_code == 302


def test_answer_does_not_tell_who_has_an_account(site):
    known, unknown = site.ask("boss@x.example"), site.ask()
    assert known.json() == unknown.json() and known.status_code == unknown.status_code
    assert [to for to, _ in site.mails] == ["new@x.example"]


def test_one_link_at_a_time(site):
    site.ask()
    site.ask()
    assert len(site.mails) == 1
    for link in site.links.values():
        link["expires_at"] -= dt.timedelta(minutes=11)
    site.ask()
    assert len(site.mails) == 2


def test_link_that_was_not_sent_is_not_kept(site):
    site.mail_works = False
    site.ask()
    assert site.links == {}


@pytest.mark.parametrize("address", ["", "x", "a@b", "a@x.example,b@x.example", "a b@x.example", "a@x.example\nb",
                                     "<a@x.example>", "a@" + "x" * 250 + ".example"])
def test_invalid_address(site, address):
    assert site.ask(address).status_code == 422 and site.mails == []


@pytest.mark.parametrize("username", ["", "a", "Admin", "api:key", "a b", "-a", "x" * 40, "ünal"])
def test_invalid_username(site, username):
    assert site.join(invite(site), username).status_code == 422 and len(site.users) == 1


def test_a_mistake_does_not_use_up_the_link(site):
    token = invite(site)
    assert site.join(token, password="short").status_code == 422
    assert site.join(token, "boss").status_code == 409   # the owner is called Boss
    assert site.join(token).status_code == 200


def test_invite_gives_access_to_the_flow_and_its_workspace(site):
    assert site.join(invite(site)).json()["graph_id"] == 7
    assert site.members == [(3, 2)] and site.flows == [(2, 7, "runner")]


def test_invite_does_not_sign_in_an_existing_account(site):
    token = invite(site, "boss@x.example")
    answer = site.http.get("/api/invite/accept", params={"token": token})
    assert answer.json()["logged_in"] is False and not answer.cookies and site.sessions == []
    assert site.flows == [(1, 7, "runner")]
    assert site.http.get("/api/invite/accept", params={"token": token}).status_code == 400


def test_warning_when_email_is_not_set_up(monkeypatch):
    monkeypatch.setenv("ALLOW_SIGNUP", "true")
    monkeypatch.delenv("AGENTMAIL_API_KEY", raising=False)
    monkeypatch.delenv("AGENTMAIL_FROM", raising=False)
    assert any("nobody can sign up" in w for w in settings.find_warnings())
    monkeypatch.setenv("ALLOW_SIGNUP", "false")
    assert not any("sign up" in w for w in settings.find_warnings())


def test_limited_per_address_of_the_sender(site, monkeypatch):
    monkeypatch.setattr(limiter, "enabled", True)
    limiter.reset()
    answers = [site.ask(f"a{i}@x.example").status_code for i in range(11)]
    limiter.reset()
    assert answers == [200] * 10 + [429]
