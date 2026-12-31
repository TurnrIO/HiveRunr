"""Email with Resend: HiveRunr's own emails, the step in a flow, and its credential."""
import base64
import json
import types

import httpx
import pytest

from app import email as mail
from app.core import resend, settings
from app.core.credential_test import check_credential
from app.nodes import get_handler
from app.nodes._utils import StepError
from app.routers import graphs

KEY = "re_hunter2"
CREDS = {"shop": json.dumps({"key": KEY, "from": "Shop <hello@shop.example>"}), "bare": KEY}


@pytest.fixture
def web(monkeypatch):
    """Stands in for the services: records requests, and gives the answers in turn."""
    w = types.SimpleNamespace(calls=[], answers=[], waits=[])

    def request(method, url, headers=None, json=None, timeout=None):
        w.calls.append(types.SimpleNamespace(method=method, url=url, headers=headers, json=json))
        status, body, *more = w.answers.pop(0) if w.answers else (200, {"id": "e1"})
        if isinstance(body, Exception):
            raise body
        return httpx.Response(status, json=body, headers=more[0] if more else {})

    monkeypatch.setattr(httpx, "request", request)
    monkeypatch.setattr(httpx, "post", lambda url, **kw: request("POST", url, **kw))
    monkeypatch.setattr(resend.time, "sleep", w.waits.append)
    for name in ("RESEND_API_KEY", "RESEND_FROM", "AGENTMAIL_API_KEY", "AGENTMAIL_FROM"):
        monkeypatch.delenv(name, raising=False)
    return w


def step(context=None, **config):
    config = {"credential": "shop", "to": "a@x.example", "subject": "Hi", "text": "Hello", **config}
    logger = types.SimpleNamespace(info=lambda *a: None)
    return get_handler("action.resend")(config, {}, context or {}, logger, creds=CREDS)


def use(monkeypatch, service):
    monkeypatch.setenv(f"{service}_API_KEY", "k-" + service)
    monkeypatch.setenv(f"{service}_FROM", f"Bot <{service.lower()}@x.example>")


# ── HiveRunr's own emails ─────────────────────────────────────────────────────

def test_no_service(web):
    assert settings.email_service() is None and not mail.send_email("a@x.example", "s", "<p>h</p>")
    assert not web.calls


def test_own_emails_go_through_the_service_that_is_set_up(web, monkeypatch):
    use(monkeypatch, "AGENTMAIL")
    assert mail.send_email("a@x.example, b@x.example", "s", "<p>h</p>")
    assert web.calls[0].url.startswith("https://api.agentmail.to/v0/inboxes/")
    use(monkeypatch, "RESEND")   # goes first when both are set
    assert mail.send_email("a@x.example, b@x.example", "s", "<p>h</p>")
    call = web.calls[1]
    assert call.url == "https://api.resend.com/emails" and call.headers["Authorization"] == "Bearer k-RESEND"
    assert call.headers["User-Agent"]   # Resend refuses requests without one
    assert call.json == {"from": "Bot <resend@x.example>", "to": ["a@x.example", "b@x.example"], "subject": "s",
                         "html": "<p>h</p>", "text": "h"}


@pytest.mark.parametrize("service", ["RESEND", "AGENTMAIL"])
@pytest.mark.parametrize("answer", [(403, {"name": "validation_error", "message": "The domain is not verified"}),
                                    (0, httpx.ConnectTimeout("slow"))])
def test_a_refused_email_is_not_reported_as_sent(web, monkeypatch, service, answer):
    use(monkeypatch, service)
    web.answers = [answer]
    assert mail.send_email("a@x.example", "s", "<p>h</p>") is False


@pytest.mark.parametrize("works", [True, False])
def test_invite_says_whether_the_email_was_sent(monkeypatch, works):
    made = []
    monkeypatch.setattr(graphs, "_check_admin", lambda r: {"id": 1, "username": "o", "role": "owner"})
    monkeypatch.setattr(graphs, "_get_flow", lambda *a: {"id": 7, "name": "f"})
    monkeypatch.setattr(graphs, "create_invite_token", lambda *a: made.append(a))
    monkeypatch.setattr(graphs, "log_audit", lambda *a: None)
    monkeypatch.setattr(mail, "_is_configured", lambda: True)
    monkeypatch.setattr(mail, "send_email", lambda *a: works)
    answer = graphs.api_invite_to_flow(7, graphs.InviteBody(email="a@x.example", role="viewer"),
                                       types.SimpleNamespace(client=None))
    assert answer["email_sent"] is works and answer["invite_url"] and len(made) == 1


def test_sign_up_opens_with_resend(monkeypatch, web):
    monkeypatch.setenv("ALLOW_SIGNUP", "true")
    assert not settings.signup_open()
    use(monkeypatch, "RESEND")
    assert settings.signup_open()


# ── the step ──────────────────────────────────────────────────────────────────

def test_step_sends_what_is_filled_in(web):
    out = step({"o": {"n": 5, "to": ["a@x.example", "b@x.example"]}}, to="{{o.to}}", subject="Order {{o.n}}",
               html="<b>{{o.n}}</b>", cc='"Doe, Jane" <j@x.example>, c@x.example', reply_to="r@x.example",
               scheduled_at="2027-01-31T09:00:00Z", filename="a.csv", attachment="é;1\n")
    assert out == {"sent": True, "id": "e1", "to": ["a@x.example", "b@x.example"], "subject": "Order 5"}
    (call,) = web.calls
    assert base64.b64decode(call.json.pop("attachments")[0]["content"]).decode() == "é;1\n"
    assert call.json == {
        "from": "Shop <hello@shop.example>", "to": ["a@x.example", "b@x.example"], "subject": "Order 5",
        "html": "<b>5</b>", "text": "Hello", "cc": ['"Doe, Jane" <j@x.example>', "c@x.example"],
        "reply_to": ["r@x.example"], "scheduled_at": "2027-01-31T09:00:00Z"}


def test_step_sends_a_file_as_it_is(web):
    pdf = base64.b64encode(b"%PDF-\xff").decode()
    step(filename="a.pdf", attachment=pdf, attachment_is="base64")
    assert web.calls[0].json["attachments"] == [{"filename": "a.pdf", "content": pdf}]


@pytest.mark.parametrize("config, says", [
    ({"to": ""}, "To is empty"),
    ({"to": "a@x.example, jane"}, 'not an email address: "jane"'),
    ({"to": ",".join(["a@x.example"] * 51)}, "allows 50"),
    ({"subject": " "}, "Subject is empty"),
    ({"text": ""}, "fill in HTML or Text"),
    ({"credential": "bare"}, "From needs an email address"),
    ({"credential": "gone"}, 'no credential "gone"'),
    ({"credential": ""}, "needs a credential"),
    ({"attachment": "x"}, "needs a file name"),
    ({"attachment": "not base64!", "filename": "a", "attachment_is": "base64"}, "is not base64"),
])
def test_step_with_a_mistake_sends_nothing(web, config, says):
    with pytest.raises(StepError, match=says):
        step(**config)
    assert not web.calls


def test_step_says_what_resend_answered(web):
    web.answers = [(403, {"name": "validation_error", "message": "The shop.example domain is not verified."})]
    with pytest.raises(StepError, match="Resend refused it: The shop.example domain is not verified") as failed:
        step()
    assert KEY not in str(failed.value)


def test_too_fast_waits_and_does_not_send_twice(web):
    fast = {"name": "rate_limit_exceeded", "message": "Too many requests"}
    web.answers = [(429, fast, {"retry-after": "1"}), (429, fast, {"retry-after": "3600"}), (200, {"id": "e2"})]
    assert step()["id"] == "e2"
    assert web.waits == [1, resend.LONGEST_WAIT]
    assert len({c.headers["Idempotency-Key"] for c in web.calls}) == 1
    web.answers = [(429, {"name": "daily_quota_exceeded", "message": "Quota"})]   # waiting does not help
    with pytest.raises(StepError, match="Quota"):
        step()
    assert len(web.calls) == 4


# ── the Test button ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("answer, ok, says", [
    ((200, {"data": [{"name": "shop.example", "status": "verified"}, {"name": "b", "status": "pending"}]}), True, "Verified: shop.example"),
    ((200, {"data": []}), True, "no domain is verified"),
    ((401, {"name": "restricted_api_key", "message": "This API key is restricted to only send emails"}), True, "may only send"),
    ((403, {"name": "restricted_api_key", "message": "API key is not active"}), False, "not active"),
    ((400, {"name": "validation_error", "message": "API key is invalid"}), False, "API key is invalid"),
])
def test_credential(web, answer, ok, says):
    web.answers = [answer]
    result = check_credential("resend", CREDS["shop"])
    assert result["ok"] is ok and says in result["message"]
    assert [(c.method, c.url) for c in web.calls] == [("GET", "https://api.resend.com/domains")]
