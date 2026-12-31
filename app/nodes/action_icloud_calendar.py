"""iCloud Calendar action node: list, add and change events."""
import os
import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import recurring_ical_events
from icalendar import Alarm, Calendar, Event

from app.nodes import _icloud
from app.nodes._utils import StepError, _render, whole_number

NODE_TYPE = "action.icloud_calendar"
LABEL = "iCloud Calendar"
MOST_DAYS = 366
DAY = timedelta(days=1)
TEXTS = {"title": "summary", "location": "location", "notes": "description", "url": "url"}


def _zone(name: str) -> ZoneInfo:
    name = name or os.environ.get("APP_TIMEZONE") or "UTC"
    try:
        return ZoneInfo(name)
    except (OSError, ValueError, KeyError):
        raise StepError(f'"{name}" is not a time zone. Example: Europe/London') from None


def _when(text: str, name: str, zone: ZoneInfo) -> date | datetime | None:
    """A date for a whole day, or a moment in the time zone of the step."""
    if not text:
        return None
    words = {"today": 0, "tomorrow": 1}
    if text.lower() in words:
        return datetime.now(zone).date() + words[text.lower()] * DAY
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise StepError(f'{name} is not a date: "{text[:40]}". Write 2027-01-31, or 2027-01-31 14:00') from None
    return moment.replace(tzinfo=zone) if moment.tzinfo is None else moment.astimezone(zone)


def _is_day(value) -> bool:
    return not isinstance(value, datetime)


def _moment(value, zone: ZoneInfo) -> datetime:
    if _is_day(value):
        return datetime.combine(value, time(), zone)
    return value.replace(tzinfo=zone) if value.tzinfo is None else value.astimezone(zone)


def _times(event) -> tuple:
    """Start and end as iCalendar has them: the end of whole days is the day after."""
    start = event.decoded("dtstart")
    if "dtend" in event:
        return start, event.decoded("dtend")
    return start, start + (event.decoded("duration") if "duration" in event else DAY if _is_day(start) else timedelta())


def _shown(event, event_id: str, calendar: str, repeats: bool, zone: ZoneInfo) -> dict:
    start, end = _times(event)
    whole = _is_day(start)
    guests = event.get("attendee", [])
    return {"id": event_id, "calendar": calendar, "title": str(event.get("summary", "")),
            "start": start.isoformat() if whole else _moment(start, zone).isoformat(),
            "end": max(start, end - DAY).isoformat() if whole else _moment(end, zone).isoformat(),
            "all_day": whole, "location": str(event.get("location", "")), "notes": str(event.get("description", "")),
            "url": str(event.get("url", "")), "repeats": repeats,
            "guests": [str(g).removeprefix("mailto:") for g in (guests if isinstance(guests, list) else [guests])]}


def _repeats(calendar: Calendar) -> bool:
    return any(e.get(k) for e in calendar.walk("VEVENT") for k in ("rrule", "rdate", "recurrence-id"))


def _set_times(event, start, end) -> None:
    """Fill in when an event is. The end of whole days is the last day here."""
    if _is_day(start) != _is_day(end):
        raise StepError("Start and End must both have a time, or both be only a date")
    if end < start:
        raise StepError("The event ends before it starts")
    for name in ("dtstart", "dtend", "duration"):
        event.pop(name, None)
    event.add("dtstart", start)
    event.add("dtend", end + DAY if _is_day(end) else end)


def _choose(calendars: list, name: str) -> dict:
    """The calendar for a new event."""
    usable = [c for c in calendars if c["can_change"]]
    found = _named(calendars, name) if name else usable
    if len(found) != 1:
        raise StepError(f"{f'There are {len(found)} calendars called {name}' if name else 'Choose a calendar'}. "
                        f"You can use: {', '.join(c['name'] for c in usable) or 'none'}")
    if not found[0]["can_change"]:
        raise StepError(f'You can only read the calendar "{found[0]["name"]}"')
    return found[0]


def _named(calendars: list, name: str) -> list:
    found = [c for c in calendars if name in (c["id"], c["name"])] or [
        c for c in calendars if c["name"].casefold() == name.casefold()]
    if not found:
        raise StepError(f'There is no calendar "{name}". There is: {", ".join(c["name"] for c in calendars) or "none"}')
    return found


def _list(icloud, setting, zone, logger) -> dict:
    first = _when(setting("from"), "From", zone) or datetime.now(zone)
    days = whole_number(setting("days"), "Days", 7)
    if days > MOST_DAYS:
        raise StepError(f"Days may be {MOST_DAYS} at most")
    start = _moment(first, zone)
    end = start + timedelta(days=days)
    most = whole_number(setting("max_events"), "Most events", 100)
    words = setting("search").casefold()
    calendars = icloud.all()
    if setting("calendar"):
        calendars = _named(calendars, setting("calendar"))
    found = []
    for calendar in calendars:
        for event_id, text in icloud.events(calendar, start, end):
            try:
                parsed = Calendar.from_ical(text)
                repeats = _repeats(parsed)
                happen = [e for e in recurring_ical_events.of(parsed).between(start - DAY, end + DAY)
                          if str(e.get("status", "")).upper() != "CANCELLED"]
                shown = [(_times(e), _shown(e, event_id, calendar["name"], repeats, zone)) for e in happen]
            except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError,
                    recurring_ical_events.InvalidCalendar) as exc:
                # one broken invitation must not hide all other events
                logger.warning("iCloud Calendar: left out an event that cannot be read (%s): %s", type(exc).__name__, event_id)
                continue
            for (begins, ends), event in shown:
                begins, ends = _moment(begins, zone), _moment(ends, zone)
                if begins < end and (ends > start or begins >= start) and (
                        not words or any(words in event[k].casefold() for k in ("title", "location", "notes"))):
                    found.append((begins, event["title"], event))
    found.sort(key=lambda e: e[:2])
    events = [e for _, _, e in found[:most]]
    logger.info("iCloud Calendar: %d event(s) in %d calendar(s)", len(found), len(calendars))
    return {"events": events, "count": len(events), "more": len(found) > most, "event": events[0] if events else None}


def _alarm(minutes: str, title: str) -> Alarm:
    alarm = Alarm()
    alarm.add("action", "DISPLAY")
    alarm.add("description", title or "Reminder")
    alarm.add("trigger", -timedelta(minutes=int(minutes)))
    return alarm


def _finish(calendar: Calendar) -> bytes:
    calendar.add_missing_timezones()
    return calendar.to_ical()


def _add(icloud, setting, zone, texts, alert) -> dict:
    if not texts.get("title"):
        raise StepError("Title is empty")
    start = _when(setting("start"), "Start", zone)
    if start is None:
        raise StepError("Start is empty")
    end = _when(setting("end"), "End", zone) or (start if _is_day(start) else _later(start, timedelta(hours=1)))
    event = Event()
    uid = str(uuid.uuid4()).upper()
    now = datetime.now(timezone.utc)
    event.add("uid", uid)
    event.add("dtstamp", now)
    event.add("created", now)
    _set_times(event, start, end)
    for name, value in texts.items():
        event.add(TEXTS[name], value)
    if alert:
        event.add_component(_alarm(alert, texts["title"]))
    calendar = Calendar()
    calendar.add("version", "2.0")
    calendar.add("prodid", "-//HiveRunr//iCloud Calendar//EN")
    calendar.add_component(event)
    target = _choose(icloud.all(), setting("calendar"))
    event_id = f"{target['id'].rstrip('/')}/{uid}.ics"
    icloud.write(event_id, _finish(calendar))
    return {"id": event_id, "event": _shown(event, event_id, target["name"], False, zone)}


def _later(moment: datetime, by: timedelta) -> datetime:
    """The clock may change in between, so count in UTC."""
    return (moment.astimezone(timezone.utc) + by).astimezone(moment.tzinfo)


def _change(icloud, setting, zone, texts, alert) -> dict:
    event_id = setting("event_id")
    if not event_id:
        raise StepError("Event ID is empty. Use the id of an event that this step listed or added")
    start, end = _when(setting("start"), "Start", zone), _when(setting("end"), "End", zone)
    if not (texts or start or end or alert):
        raise StepError("There is nothing to change: fill in what should be different")
    text, version = icloud.read(event_id)
    if not version:
        raise StepError("iCloud did not say which version of the event this is, so it was not changed")
    try:
        calendar = Calendar.from_ical(text)
        events = calendar.walk("VEVENT")
        repeats = _repeats(calendar)
        event = next((e for e in events if "recurrence-id" not in e), events[0])
        old_start, old_end = _times(event)
    except (ValueError, KeyError, IndexError):
        raise StepError("This event cannot be read") from None
    if start or end:
        if repeats:
            raise StepError("The time of a repeating event cannot be changed here, only its title, place, notes and link")
        if end is None:
            length = old_end - old_start
            if _is_day(start) and _is_day(old_start):
                end = start + length - DAY
            elif _is_day(start):
                end = start
            else:
                end = _later(start, timedelta(hours=1) if _is_day(old_start) else
                             _moment(old_end, zone).astimezone(timezone.utc) - _moment(old_start, zone).astimezone(timezone.utc))
        _set_times(event, start or (old_start if _is_day(old_start) else _moment(old_start, zone)), end)
        number = int(event.pop("sequence", 0))
        event.add("sequence", number + 1)
    now = datetime.now(timezone.utc)
    for part in events:   # a repeating event may have days that differ
        for name, value in texts.items():
            part.pop(TEXTS[name], None)
            part.add(TEXTS[name], value)
        if alert:
            part.subcomponents = [c for c in part.subcomponents if c.name != "VALARM"]
            part.add_component(_alarm(alert, str(part.get("summary", ""))))
        for name in ("last-modified", "dtstamp"):
            part.pop(name, None)
            part.add(name, now)
    icloud.write(event_id, _finish(calendar), version)
    name = next((c["name"] for c in icloud.all() if event_id.startswith(c["id"])), "")
    return {"id": event_id, "event": _shown(event, event_id, name, repeats, zone)}


def run(config, inp, context, logger, creds=None, **kwargs):
    def setting(name):
        return _render(config.get(name) or "", context, creds).strip()

    operation = setting("operation") or "list"
    zone = _zone(setting("timezone"))
    texts = {name: setting(name) for name in ("title", "location", "notes", "url") if setting(name)}
    alert = setting("alert")
    if alert and not (alert.isascii() and alert.isdigit() and int(alert) <= 40320):
        raise StepError("Alert must be a number of minutes, 40320 (four weeks) at most")
    with _icloud.Calendars(**_icloud.account(config, context, creds)) as icloud:
        if operation == "list":
            return _list(icloud, setting, zone, logger)
        if operation == "calendars":
            calendars = icloud.all()
            return {"calendars": calendars, "count": len(calendars)}
        if operation == "add":
            return _add(icloud, setting, zone, texts, alert)
        if operation == "change":
            return _change(icloud, setting, zone, texts, alert)
    raise StepError(f'iCloud Calendar cannot do "{operation}"')
