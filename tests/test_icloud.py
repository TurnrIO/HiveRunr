"""The iCloud steps, against a small calendar server and mailbox that answer the way Apple's do."""
import json
import logging
import re
import smtplib
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.core.credential_test import check_credential
from app.nodes import _icloud, action_icloud_calendar, action_icloud_mail, action_icloud_send, trigger_email
from app.nodes._utils import StepError

SECRET = json.dumps({"username": "jane@example.com", "password": "abcd-efgh", "email": "jane@icloud.com"})
CREDS = {"apple": SECRET}
HOME = "/123/calendars/"
LOG = logging.getLogger("test")


def ics(*lines, uid="a"):
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Apple//EN", "BEGIN:VEVENT", f"UID:{uid}",
                        "DTSTAMP:20270101T000000Z", *lines, "END:VEVENT", "END:VCALENDAR", ""])


class Apple:
    """Calendar "Home" can be changed, "Holidays" only read, and Reminders holds tasks."""

    def __init__(self):
        self.events, self.asked, self.password = {}, [], "abcd-efgh"
        self.names_only, self.no = False, 401
        self.move_to = None

    def put(self, name, text, calendar="home"):
        self.events[f"{HOME}{calendar}/{name}.ics"] = [text, 1]

    def answer(self, request):
        self.asked.append(request)
        path, body = request.url.path, request.content.decode()
        user = httpx.BasicAuth("jane@example.com", self.password)
        if request.headers["authorization"] != next(user.auth_flow(httpx.Request("GET", "https://x"))).headers["authorization"]:
            return httpx.Response(self.no)
        if self.move_to:
            return httpx.Response(302, headers={"location": self.move_to})
        if request.method == "GET":
            found = self.events.get(path)
            return httpx.Response(200, text=found[0], headers={"etag": f'"{found[1]}"'}) if found else httpx.Response(404)
        if request.method == "PUT":
            if "/holidays/" in path:
                return httpx.Response(403)
            old = self.events.get(path)
            match = request.headers.get("if-match")
            if (old and request.headers.get("if-none-match")) or (match and (not old or match != f'"{old[1]}"')):
                return httpx.Response(412)
            self.events[path] = [body, old[1] + 1 if old else 1]
            return httpx.Response(204 if old else 201)
        if "current-user-principal" in body:
            return self.found(("/", "<d:current-user-principal><d:href>/123/principal/</d:href></d:current-user-principal>"))
        if "calendar-home-set" in body:
            return self.found(("/123/principal/", f"<c:calendar-home-set><d:href>https://p42-caldav.icloud.com:443{HOME}</d:href></c:calendar-home-set>"))
        if request.method == "PROPFIND":
            assert request.url.host == "p42-caldav.icloud.com" and request.headers["depth"] == "1"
            return self.found((HOME, "<d:resourcetype><d:collection/></d:resourcetype>"),
                              *(self.calendar(*c) for c in (("home", "Home", "VEVENT", "write"), ("holidays", "Holidays", "VEVENT", "read"),
                                                            ("tasks", "Reminders", "VTODO", "write"))))
        assert "UID" not in body   # iCloud refuses to search for it
        if "calendar-multiget" in body:
            return self.found(*((h, self.data(h)) for h in re.findall("<d:href>([^<]+)", body)))
        return self.found(*((h, "" if self.names_only else self.data(h)) for h in self.events if h.startswith(path)))

    def data(self, href):
        return f"<c:calendar-data>{_icloud.escape(self.events[href][0])}</c:calendar-data>"

    def calendar(self, path, name, kind, right):
        return (f"{HOME}{path}/", f"<d:displayname>{name}</d:displayname><d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
                f'<c:supported-calendar-component-set><c:comp name="{kind}"/></c:supported-calendar-component-set>'
                f"<d:current-user-privilege-set><d:privilege><d:read/></d:privilege><d:privilege><d:{right}/></d:privilege></d:current-user-privilege-set>")

    def found(self, *things):
        return httpx.Response(207, text=f"<d:multistatus {_icloud.SPACES}>" + "".join(
            f"<d:response><d:href>{h}</d:href><d:propstat><d:prop>{p}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
            for h, p in things) + "</d:multistatus>")


@pytest.fixture
def apple(monkeypatch):
    server, client = Apple(), httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(server.answer), **kw))
    return server


def cal(operation="list", creds=CREDS, **config):
    return action_icloud_calendar.run({"credential": "apple", "operation": operation, "timezone": "Europe/Berlin", **config}, {}, {}, LOG, creds)


def titles(**config):
    return [e["title"] for e in cal(**{"from": "2027-03-01", "days": "7", **config})["events"]]


# ── Calendar ─────────────────────────────────────────────────────────────────

def test_calendars_without_reminders(apple):
    assert cal("calendars") == {"count": 2, "calendars": [
        {"name": "Home", "id": HOME + "home/", "can_change": True},
        {"name": "Holidays", "id": HOME + "holidays/", "can_change": False}]}


@pytest.mark.parametrize("names_only", [False, True])
def test_list_shows_what_an_event_is(apple, names_only):
    apple.names_only = names_only
    apple.put("a", ics("SUMMARY:Lunch & talk", "DTSTART:20270302T110000Z", "DTEND:20270302T120000Z", "LOCATION:Café",
                       "DESCRIPTION:One\\nTwo", "URL:https://example.com", "ATTENDEE:mailto:sam@example.com"))
    out = cal(**{"from": "2027-03-01"})
    assert out["event"] == {
        "id": HOME + "home/a.ics", "calendar": "Home", "title": "Lunch & talk", "start": "2027-03-02T12:00:00+01:00",
        "end": "2027-03-02T13:00:00+01:00", "all_day": False, "location": "Café", "notes": "One\nTwo",
        "url": "https://example.com", "repeats": False, "guests": ["sam@example.com"]}
    assert out["events"] == [out["event"]] and out["count"] == 1 and out["more"] is False


def test_list_works_out_repeating_events(apple):
    apple.put("w", ics("SUMMARY:Standup", "DTSTART;TZID=Europe/Berlin:20260105T090000", "DTEND;TZID=Europe/Berlin:20260105T091500",
                       "RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR", "EXDATE;TZID=Europe/Berlin:20270303T090000"))
    events = cal(**{"from": "2027-03-26", "days": "5"})["events"]   # the clock changes on the 28th
    assert [e["start"] for e in events] == ["2027-03-26T09:00:00+01:00", "2027-03-29T09:00:00+02:00"]
    assert events[0]["repeats"] is True
    assert [e["start"][:10] for e in cal(**{"from": "2027-03-01"})["events"]] == ["2027-03-01", "2027-03-05"]


def test_list_order_and_limits(apple):
    apple.put("late", ics("SUMMARY:Late", "DTSTART:20270302T200000Z", "DTEND:20270302T210000Z"))
    apple.put("day", ics("SUMMARY:Trip", "DTSTART;VALUE=DATE:20270302", "DTEND;VALUE=DATE:20270304"), "holidays")
    apple.put("before", ics("SUMMARY:Before", "DTSTART:20270228T100000Z", "DTEND:20270228T110000Z"))
    apple.put("after", ics("SUMMARY:After", "DTSTART:20270308T100000Z", "DTEND:20270308T110000Z"))
    apple.put("over", ics("SUMMARY:Night", "DTSTART:20270228T220000Z", "DTEND:20270301T040000Z"))
    apple.put("off", ics("SUMMARY:Off", "STATUS:CANCELLED", "DTSTART:20270302T100000Z", "DTEND:20270302T110000Z"))
    assert titles() == ["Night", "Trip", "Late"]
    assert titles(calendar="holidays") == ["Trip"] and titles(search="LATE") == ["Late"]
    trip = cal(**{"from": "2027-03-01", "calendar": "Holidays"})["event"]
    assert (trip["start"], trip["end"], trip["all_day"]) == ("2027-03-02", "2027-03-03", True)
    out = cal(**{"from": "2027-03-01", "max_events": "1"})
    assert out["count"] == 1 and out["more"] is True
    # a wider search, for events that were moved out of a series
    assert 'start="20270128T23' in apple.asked[-1].content.decode()


def test_nothing_found(apple):
    assert cal() == {"events": [], "count": 0, "more": False, "event": None}


def test_one_broken_event_does_not_hide_the_others(apple, caplog):
    apple.put("bad", "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:nonsense\r\nEND:VEVENT\r\nEND:VCALENDAR")
    apple.put("cut", "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:2027")
    apple.put("good", ics("SUMMARY:Good", "DTSTART:20270302T200000Z", "DTEND:20270302T210000Z"))
    assert titles() == ["Good"]
    assert "left out" in caplog.text


def test_today_and_tomorrow(apple):
    day = datetime.now(ZoneInfo("Europe/Berlin")).date() + timedelta(days=1)
    apple.put("t", ics("SUMMARY:Tomorrow", f"DTSTART;VALUE=DATE:{day:%Y%m%d}"))
    assert cal(**{"from": "Tomorrow", "days": "1"})["count"] == 1
    assert cal(**{"from": "today", "days": "1"})["count"] == 0


def test_add_an_event(apple):
    out = cal("add", calendar="home", title='Lunch, "Sam"; Jo', start="2027-07-01 12:30", location="Café", alert="30", notes="a\nb")
    text = apple.events[out["id"]][0]
    assert "DTSTART;TZID=Europe/Berlin:20270701T123000" in text and "DTEND;TZID=Europe/Berlin:20270701T133000" in text
    assert "BEGIN:VTIMEZONE" in text and "TRIGGER:-PT30M" in text
    uid = re.search(r"\nUID:(\S+)", text)[1]
    assert out["id"] == f"{HOME}home/{uid}.ics" and apple.asked[-1].headers["if-none-match"] == "*"
    listed = cal(**{"from": "2027-07-01", "days": "1"})["event"]
    assert listed == out["event"]
    assert (listed["title"], listed["notes"]) == ('Lunch, "Sam"; Jo', "a\nb")


def test_add_a_whole_day(apple):
    out = cal("add", calendar="Home", title="Trip", start="2027-07-01", end="2027-07-03")
    assert "DTEND;VALUE=DATE:20270704" in apple.events[out["id"]][0]
    assert out["event"]["end"] == "2027-07-03"
    assert cal("add", title="One", start="2027-07-01")["event"]["end"] == "2027-07-01"   # the only calendar that can be changed


@pytest.mark.parametrize("config, message", [
    ({"start": "2027-07-01"}, "Title is empty"),
    ({"title": "x"}, "Start is empty"),
    ({"title": "x", "start": "next week"}, "not a date"),
    ({"title": "x", "start": "2027-07-01", "end": "2027-07-01 10:00"}, "both"),
    ({"title": "x", "start": "2027-07-02", "end": "2027-07-01"}, "ends before"),
    ({"title": "x", "start": "2027-07-02", "calendar": "Holidays"}, "only read"),
    ({"title": "x", "start": "2027-07-02", "calendar": "Work"}, 'no calendar "Work"'),
    ({"title": "x", "start": "2027-07-02", "alert": "soon"}, "Alert"),
    ({"title": "x", "start": "2027-07-02", "timezone": "Mars"}, "not a time zone"),
])
def test_mistakes_when_adding(apple, config, message):
    with pytest.raises(StepError, match=message):
        cal("add", **config)
    assert not apple.events


def test_change_only_what_is_filled_in(apple):
    apple.put("a", ics("SUMMARY:Old", "LOCATION:Here", "X-APPLE-THING:keep", "SEQUENCE:4",
                       "DTSTART;TZID=Europe/Berlin:20270301T100000", "DTEND;TZID=Europe/Berlin:20270301T113000"))
    out = cal("change", event_id=HOME + "home/a.ics", title="New", start="2027-03-02 15:00")
    assert (out["event"]["title"], out["event"]["location"], out["event"]["calendar"]) == ("New", "Here", "Home")
    assert (out["event"]["start"], out["event"]["end"]) == ("2027-03-02T15:00:00+01:00", "2027-03-02T16:30:00+01:00")
    text = apple.events[HOME + "home/a.ics"][0]
    assert "X-APPLE-THING:keep" in text and "SEQUENCE:5" in text and "Old" not in text and text.count("UID:") == 1


def test_change_the_end_or_the_kind(apple):
    apple.put("a", ics("SUMMARY:x", "DTSTART:20270301T100000Z", "DURATION:PT1H"))
    change = lambda **kw: cal("change", event_id=HOME + "home/a.ics", **kw)["event"]   # noqa: E731
    assert change(end="2027-03-01 14:00")["end"] == "2027-03-01T14:00:00+01:00"
    assert "DURATION" not in apple.events[HOME + "home/a.ics"][0]
    assert change(start="2027-03-05")["end"] == "2027-03-05"
    assert change(start="2027-03-06 09:00")["end"] == "2027-03-06T10:00:00+01:00"


def test_repeating_event_keeps_its_time(apple):
    apple.put("w", ics("SUMMARY:Standup", "DTSTART:20270301T090000Z", "DTEND:20270301T091500Z", "RRULE:FREQ=DAILY"))
    with pytest.raises(StepError, match="repeating"):
        cal("change", event_id=HOME + "home/w.ics", start="2027-03-02 10:00")
    cal("change", event_id=HOME + "home/w.ics", title="Daily")
    assert titles() == ["Daily"] * 7


def test_someone_else_changed_it(apple, monkeypatch):
    apple.put("a", ics("SUMMARY:x", "DTSTART:20270301T100000Z", "DTEND:20270301T110000Z"))
    read = _icloud.Calendars.read
    monkeypatch.setattr(_icloud.Calendars, "read", lambda self, i: (read(self, i)[0], '"old"'))
    with pytest.raises(StepError, match="changed by someone else"):
        cal("change", event_id=HOME + "home/a.ics", title="y")


@pytest.mark.parametrize("event_id", ["https://evil.example/123/calendars/x", "/999/calendars/home/a.ics",
                                      HOME + "../../999/a.ics", HOME + "%2e%2e/%2e%2e/999/a.ics", "a"])
def test_event_of_another_account(apple, event_id):
    if "evil" in event_id:   # only the path counts, so this is asked of Apple
        with pytest.raises(StepError, match="cannot find"):
            cal("change", event_id=event_id, title="x")
    else:
        with pytest.raises(StepError, match="not the ID"):
            cal("change", event_id=event_id, title="x")
    assert all(r.url.host.endswith(".icloud.com") for r in apple.asked)


@pytest.mark.parametrize("site", ["https://evil.example/", "http://caldav.icloud.com/", "https://evilicloud.com/", "https://icloud.com.evil.example/"])
def test_the_password_only_goes_to_apple(apple, site):
    apple.move_to = site
    with pytest.raises(StepError, match="not Apple's"):
        cal()
    assert len(apple.asked) == 1


@pytest.mark.parametrize("status", [401, 403])
def test_wrong_password(apple, status):
    apple.password, apple.no = "other", status
    with pytest.raises(StepError, match="app-specific password") as error:
        cal()
    assert "abcd" not in str(error.value)


@pytest.mark.parametrize("secret, message", [
    (None, "no credential"), ("just-a-password", "Apple Account"), ('{"username": "jane", "password": "x"}', "Apple Account"),
    ('{"username": "a@b.c"}', "Apple Account"), ("[]", "Apple Account")])
def test_unusable_credential(secret, message):
    with pytest.raises(StepError, match=message):
        cal(creds={"other": "x"} if secret is None else {"apple": secret})


# ── Mail ─────────────────────────────────────────────────────────────────────

def letter(subject, body="Hi", charset="utf-8"):
    return (f"Subject: {subject}\r\nFrom: Shop <shop@example.com>\r\nTo: jane@icloud.com\r\nContent-Type: text/plain; charset={charset}"
            f"\r\n\r\n{body}").encode()


class Mailbox:
    mail, folders, users, log, marked = {}, (), (), [], []

    def __init__(self, host, port, ssl_context, timeout):
        assert host == "imap.mail.me.com" and ssl_context.check_hostname
        self.literal = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    shutdown = __exit__

    def login(self, user, password):
        self.log.append(user)
        if user not in self.users:
            raise action_icloud_mail.imaplib.IMAP4.error("[AUTHENTICATIONFAILED]")

    def select(self, folder, readonly):
        self.log.append((folder, readonly))
        return ("OK", [b"1"]) if folder in self.folders else ("NO", [b"no"])

    def uid(self, command, *rest):
        self.log.append((command, *rest))
        if command == "SEARCH":
            text, self.literal = self.literal, None
            wanted = [n for n, m in self.mail.items() if text is None or text.lower() in m.lower()]
            return "OK", [" ".join(map(str, wanted)).encode()]
        if command == "FETCH":
            return "OK", [(b"1 (UID 1 BODY[] {5}", self.mail[int(rest[0])]), b")"]
        self.marked.append(rest)
        return "OK", [None]


@pytest.fixture
def mailbox(monkeypatch):
    for name, value in {"mail": {3: letter("Invoice 3"), 10: letter("Hello"), 9: letter("Invoice 9")}, "log": [], "marked": [],
                        "folders": ('"INBOX"', '"Sent Messages"', '"B&APw-ro &- mehr"'), "users": ("jane",)}.items():
        monkeypatch.setattr(Mailbox, name, value)
    monkeypatch.setattr(action_icloud_mail.imaplib, "IMAP4_SSL", Mailbox)
    return Mailbox


def read(**config):
    return action_icloud_mail.run({"credential": "apple", **config}, {}, {}, LOG, CREDS)


def test_newest_first(mailbox):
    out = read(max_messages="2")
    assert [e["subject"] for e in out["emails"]] == ["Hello", "Invoice 9"]
    assert out["email"]["from"] == "Shop <shop@example.com>" and out["count"] == 2 and out["more"] is True
    assert ("SEARCH", "UNSEEN") in mailbox.log and ('"INBOX"', True) in mailbox.log and not mailbox.marked


def test_search_and_mark(mailbox):
    out = read(subject='invoice', which="all", days="3", mark_read="yes")
    assert [e["subject"] for e in out["emails"]] == ["Invoice 9", "Invoice 3"] and out["more"] is False
    assert mailbox.marked == [("9,3", "+FLAGS", r"(\Seen)")]
    search = next(x for x in mailbox.log if x[0] == "SEARCH")
    assert search[:3] == ("SEARCH", "ALL", "SINCE") and re.fullmatch(r"\d{1,2}-[A-Z][a-z]{2}-\d{4}", search[3])


def test_text_to_search_for_is_never_a_command(mailbox):
    assert read(subject='x" OR ALL "', **{"from": "Zoë"})["count"] == 0
    assert not any("OR ALL" in str(x) for x in mailbox.log)


def test_folders(mailbox):
    for folder in ("Sent Messages", "Büro & mehr"):
        read(folder=folder)
    with pytest.raises(StepError, match="no folder"):
        read(folder="Nope")
    with pytest.raises(StepError, match="line break"):
        read(folder="a\r\nb")


def test_user_name_with_and_without_the_domain(mailbox):
    mailbox.users = ("jane@icloud.com",)
    read()
    assert mailbox.log[:2] == ["jane", "jane@icloud.com"]
    mailbox.users = ()
    with pytest.raises(StepError, match="jane@icloud.com.*app-specific"):
        read()


def test_subject_with_accents_keeps_its_spaces():
    subject = "=?utf-8?q?Rechnung_f=C3=BCr?= March =?utf-8?q?M=C3=A4?= =?utf-8?q?rz?="
    assert trigger_email.read_message(letter(subject))["subject"] == "Rechnung für March März"


def test_unknown_encoding_is_read_anyway():
    assert trigger_email.read_message(letter("=?nonsense?q?Hi?=", "Zoë", "nonsense"))["body"] == "Zoë"


@pytest.fixture
def post(monkeypatch):
    class Server:
        sent, refused, error = [], {}, None

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def send_message(self, message, sender, to):
            if self.error:
                raise self.error
            self.sent.append((message, sender, to))
            return self.refused

    server = Server()
    server.sent = []
    monkeypatch.setattr(action_icloud_send, "open_smtp", lambda *a: server.sent.append(a) or server)
    return server


def send(**config):
    return action_icloud_send.run({"credential": "apple", "to": "sam@example.com", "subject": "Hi", "text": "Hello", **config}, {}, {}, LOG, CREDS)


def test_send(post):
    out = send(to='"Doe, Sam" <sam@example.com>, Zoë <jo@example.com>', bcc="b@example.com", subject="Zoë\nX", html="<b>Hi</b>",
               filename="a.csv", attachment="x,y", **{"from": "Jane <shop@icloud.com>"})
    login, (message, sender, to) = post.sent
    assert login == ("smtp.mail.me.com", 587, "jane@icloud.com", "abcd-efgh")
    assert sender == "shop@icloud.com" and to == ["sam@example.com", "jo@example.com", "b@example.com"]
    text = message.as_string()
    assert "b@example.com" not in text and message["Subject"] == "Zoë X" and message["Message-ID"].endswith("@icloud.com>")
    assert {p.get_content_type() for p in message.walk()} >= {"text/plain", "text/html", "text/csv"}
    assert out["sent"] is True and out["message_id"] == message["Message-ID"]


@pytest.mark.parametrize("config, message", [
    ({"to": ""}, "To is empty"), ({"subject": " "}, "Subject is empty"), ({"text": ""}, "email is empty"),
    ({"to": "sam"}, "not an email address"), ({"to": "a@b.c x@y.z"}, "email address"), ({"from": "Jane"}, "From needs|email address"),
    ({"to": "a@b.c\r\nBcc: evil@example.com"}, "email address"),
    ({"attachment": "x"}, "file name"), ({"attachment": "x" * 21_000_000, "filename": "a.txt"}, "20 MB")])
def test_mistakes_when_sending(post, config, message):
    with pytest.raises(StepError, match=message):
        send(**config)
    assert not post.sent


@pytest.mark.parametrize("error, message", [
    (smtplib.SMTPAuthenticationError(535, b"no"), "app-specific password"),
    (smtplib.SMTPSenderRefused(550, b"not yours", "x"), "550 not yours"),
    (smtplib.SMTPRecipientsRefused({"sam@example.com": (550, b"unknown")}), "550 unknown"),
    (TimeoutError("timed out"), "cannot be reached")])
def test_refused_mail(post, error, message):
    post.error = error
    with pytest.raises(StepError, match=message):
        send()


def test_partly_refused_mail_fails(post):
    post.refused = {"jo@example.com": (550, b"unknown")}
    with pytest.raises(StepError, match="not to: jo@example.com"):
        send()


# ── Credential test ──────────────────────────────────────────────────────────

def test_the_test_button(apple, mailbox):
    result = check_credential("icloud", SECRET)
    assert result["ok"] is True and "Mail and calendars work" in result["message"] and "Home" in result["message"]
    mailbox.users = ()
    assert "mail does not" in check_credential("icloud", SECRET)["message"]
    apple.password = "other"
    assert check_credential("icloud", SECRET)["ok"] is False


def test_dates():
    zone = ZoneInfo("Europe/Berlin")
    when = action_icloud_calendar._when
    assert when("2027-01-31", "Start", zone) == date(2027, 1, 31)
    assert when("2027-01-31T10:00:00Z", "Start", zone).isoformat() == "2027-01-31T11:00:00+01:00"
