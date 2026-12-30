"""Build APScheduler triggers from standard cron expressions."""
from apscheduler.triggers.cron import CronTrigger

_DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")


def _day_number(token: str) -> int:
    n = _DAYS.index(token) if token in _DAYS else int(token)
    if not 0 <= n <= 7:
        raise ValueError(f"Day of week must be 0-7, got {token}")
    return n


def _weekdays(field: str) -> str:
    """Rewrite a day-of-week field as day names.

    Cron counts from Sunday (0 or 7), APScheduler from Monday, so "1-5" would
    run Tuesday to Saturday.
    """
    if field == "*":
        return field
    days = set()
    for part in field.lower().split(","):
        span, _, step = part.partition("/")
        first, _, last = span.partition("-")
        if span == "*":
            start, end = 0, 6
        else:
            start = _day_number(first)
            end = _day_number(last) if last else (6 if step else start)
            if end < start:      # "fri-mon" runs over the weekend
                end += 7
        days.update(d % 7 for d in range(start, end + 1, int(step or 1)))
    return ",".join(_DAYS[d] for d in sorted(days))


def cron_trigger(expression: str, timezone="UTC") -> CronTrigger:
    """Trigger for a 5-part cron expression.

    Raises ValueError if the expression is invalid. An unknown time zone name
    raises whatever the time zone library uses (a KeyError or ValueError).
    """
    fields = (expression or "").split()
    if len(fields) == 5:
        fields[4] = _weekdays(fields[4])
    return CronTrigger.from_crontab(" ".join(fields), timezone=timezone)
