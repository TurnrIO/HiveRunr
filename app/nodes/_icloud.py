"""Signing in to iCloud, and talking to its calendar server (CalDAV).

iCloud differs from the CalDAV standard: it refuses to search for a UID, and an
event that was moved out of a series is not found by its new date. So an event
is known by its address here, and repeating events are worked out by us.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree
from xml.sax.saxutils import escape

import httpx

from app.nodes._utils import StepError, _render, _resolve_cred_raw

CALDAV = "https://caldav.icloud.com/"
SIGN_IN = ("Apple refused the sign-in{0}. The password must be an app-specific password, made at account.apple.com "
           "under Sign-In and Security; Apple cancels it when you change the password of your Apple Account")
DAV, CAL = "{DAV:}", "{urn:ietf:params:xml:ns:caldav}"
XML = '<?xml version="1.0" encoding="utf-8"?>'
SPACES = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"'
MARGIN = timedelta(days=31)   # how far an event may be moved out of its series and still be found


def account(config: dict, context: dict, creds: dict) -> dict:
    """The Apple Account, its app-specific password and the iCloud Mail address in the credential."""
    name = _render(config.get("credential") or "", context, creds).strip()
    if not name:
        raise StepError("iCloud needs a credential")
    raw = _resolve_cred_raw(name, creds)
    if raw is None:
        raise StepError(f'There is no credential "{name}" in this workspace')
    try:
        fields = json.loads(raw)
        user, password, mail = (str(fields.get(k) or "").strip() for k in ("username", "password", "email"))
    except (ValueError, AttributeError):
        user = password = mail = ""
    if "@" not in user or not password:
        raise StepError("The credential needs the email address of an Apple Account and an app-specific password. "
                        "Choose the type iCloud")
    return {"username": user, "password": password, "email": mail or user}


def is_apple(url: str) -> bool:
    """The password may only go to Apple."""
    site = urlsplit(url)
    return site.scheme == "https" and f".{site.hostname or ''}".endswith(".icloud.com")


def _utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class Calendars:
    """The calendars of one account. Use it in a `with` block."""

    def __init__(self, username: str, password: str, timeout: int = 30, **_):
        self.http = httpx.Client(auth=(username, password), timeout=timeout)
        self._home = ""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.http.close()

    def ask(self, method: str, url: str, body: str | bytes = "", **headers) -> httpx.Response:
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        for _ in range(5):
            if not is_apple(url):
                raise StepError("iCloud sent the request on to a site that is not Apple's")
            try:
                answer = self.http.request(method, url, content=body or None, headers=headers)
            except httpx.TimeoutException:
                raise StepError("iCloud did not answer in time") from None
            except httpx.HTTPError as exc:
                raise StepError(f"iCloud cannot be reached: {type(exc).__name__}") from None
            if not (300 <= answer.status_code < 400 and answer.headers.get("location")):
                break
            url = urljoin(url, answer.headers["location"])
        status = answer.status_code
        if status == 401 or (status == 403 and not self._home):   # Apple uses both for a wrong password
            raise StepError(SIGN_IN.format(""))
        if status in (429, 503):
            raise StepError("iCloud is busy or gets too many requests. Try again later")
        if status == 412:
            raise StepError("The event was changed by someone else at the same moment. Run the step again")
        if status == 404:
            raise StepError("iCloud cannot find it. It may have been deleted")
        if status == 403:
            raise StepError("iCloud does not allow this. The calendar may be one that you can only read")
        if not 200 <= status < 300:
            raise StepError(f"iCloud could not do this (HTTP {status})")
        return answer

    def _look(self, method: str, url: str, body: str, depth: int) -> tuple[str, list]:
        """The address that answered, and what it said about each thing it knows."""
        answer = self.ask(method, url, XML + body, Depth=str(depth), Content_Type="application/xml; charset=utf-8")
        try:
            if b"<!DOCTYPE" in answer.content:
                raise ElementTree.ParseError
            found = ElementTree.fromstring(answer.content).findall(f"{DAV}response")
        except ElementTree.ParseError:
            raise StepError("iCloud gave an answer that cannot be read") from None
        return str(answer.url), found

    def _link(self, url: str, name: str, wanted: str) -> str:
        url, found = self._look("PROPFIND", url, f"<d:propfind {SPACES}><d:prop><{wanted}/></d:prop></d:propfind>", 0)
        href = next((e.findtext(f".//{name}/{DAV}href") for e in found), None)
        if not href:
            raise StepError("iCloud did not say where the calendars are. Open Calendar on icloud.com once with this account")
        return urljoin(url, href.strip())

    @property
    def home(self) -> str:
        if not self._home:
            person = self._link(CALDAV, f"{DAV}current-user-principal", "d:current-user-principal")
            self._home = self._link(person, f"{CAL}calendar-home-set", "c:calendar-home-set").rstrip("/") + "/"
        return self._home

    def _address(self, href: str) -> str:
        """The full address: iCloud may name another of its servers than the one of this account."""
        path = urlsplit(href.strip()).path
        folder = unquote(urlsplit(self.home).path)
        if not unquote(path).startswith(folder) or ".." in unquote(path).split("/"):
            raise StepError("This is not the ID of an event of this account. Use the id that this step gives with an event")
        return urljoin(self.home, path)

    def all(self) -> list[dict]:
        """The calendars for events, so not the lists of Reminders."""
        _, found = self._look("PROPFIND", self.home, f"<d:propfind {SPACES}><d:prop><d:displayname/><d:resourcetype/>"
                              "<d:current-user-privilege-set/><c:supported-calendar-component-set/></d:prop></d:propfind>", 1)
        calendars = []
        for entry in found:
            kinds = {c.get("name") for c in entry.iter(f"{CAL}comp")}
            if entry.find(f".//{DAV}resourcetype/{CAL}calendar") is None or (kinds and "VEVENT" not in kinds):
                continue
            rights = {right.tag for p in entry.iter(f"{DAV}privilege") for right in p}
            path = urlsplit(entry.findtext(f"{DAV}href", "").strip()).path
            calendars.append({"name": (entry.findtext(f".//{DAV}displayname") or "").strip() or path.strip("/").split("/")[-1],
                              "id": path,
                              "can_change": not rights or bool(rights & {f"{DAV}all", f"{DAV}write", f"{DAV}write-content",
                                                                         f"{DAV}bind"})})
        return calendars

    def events(self, calendar: dict, start: datetime, end: datetime) -> list[tuple[str, str]]:
        """The address and iCalendar text of everything that may happen between start and end."""
        url = self._address(calendar["id"])
        wanted = "<d:prop><d:getetag/><c:calendar-data/></d:prop>"
        _, found = self._look("REPORT", url, f'<c:calendar-query {SPACES}>{wanted}<c:filter><c:comp-filter name="VCALENDAR">'
                              f'<c:comp-filter name="VEVENT"><c:time-range start="{_utc(start - MARGIN)}" end="{_utc(end + MARGIN)}"/>'
                              "</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>", 1)
        data = {e.findtext(f"{DAV}href", "").strip(): e.findtext(f".//{CAL}calendar-data") for e in found}
        without = [href for href, text in data.items() if not text and href.endswith(".ics")]
        for i in range(0, len(without), 50):   # a server may name the events only
            hrefs = "".join(f"<d:href>{escape(h)}</d:href>" for h in without[i:i + 50])
            _, found = self._look("REPORT", url, f"<c:calendar-multiget {SPACES}>{wanted}{hrefs}</c:calendar-multiget>", 1)
            data.update((e.findtext(f"{DAV}href", "").strip(), e.findtext(f".//{CAL}calendar-data")) for e in found)
        return [(urlsplit(href).path, text) for href, text in data.items() if text]

    def read(self, event_id: str) -> tuple[str, str]:
        """The iCalendar text of an event, and the version of it."""
        answer = self.ask("GET", self._address(event_id))
        return answer.content.decode("utf-8", errors="replace"), answer.headers.get("etag", "")

    def write(self, event_id: str, content: bytes, version: str = "") -> None:
        """Save an event. Without a version it must be new."""
        only = {"If_Match": version} if version else {"If_None_Match": "*"}
        self.ask("PUT", self._address(event_id), content, Content_Type="text/calendar; charset=utf-8", **only)


def mail_names(address: str) -> list[str]:
    """What iCloud Mail may want as the user name: Apple says the part before @, or else all of it."""
    name, _, site = address.partition("@")
    return [name, address] if re.fullmatch(r"(icloud|me|mac)\.com", site, re.I) else [address]
