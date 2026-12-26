"""Clock and dates. A single place for "now", so tests can freeze it."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.config import settings

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

_frozen: datetime | None = None


def freeze(when: datetime | None) -> None:
    """For tests: stop the clock (None starts it again)."""
    global _frozen
    _frozen = when


def now_utc() -> datetime:
    return _frozen or datetime.now(timezone.utc)


def tz() -> ZoneInfo:
    return ZoneInfo(settings().timezone)


def local(when: datetime) -> datetime:
    return when.astimezone(tz())


def today() -> date:
    return local(now_utc()).date()


def now_for_model() -> dict:
    now = local(now_utc())
    return {"date": now.date().isoformat(), "time": now.strftime("%H:%M"), "weekday": WEEKDAYS[now.weekday()], "timezone": settings().timezone}


def long_date(d: date | datetime, *, with_year: bool | None = None, with_weekday: bool = False) -> str:
    """"January 5", with the year when it is not the current one."""
    g = local(d).date() if isinstance(d, datetime) else d
    year = (g.year != today().year) if with_year is None else with_year
    text = f"{MONTHS[g.month - 1]} {g.day}" + (f", {g.year}" if year else "")
    return f"{WEEKDAYS[g.weekday()]}, {text}" if with_weekday else text


def relative(d: date | datetime) -> str:
    """"today", "yesterday", "3 days ago", "in 2 weeks"."""
    g = local(d).date() if isinstance(d, datetime) else d
    n = (today() - g).days
    if n == 0:
        return "today"
    if n == 1:
        return "yesterday"
    if n == -1:
        return "tomorrow"
    a = abs(n)
    if a < 14:
        text = f"{a} days"
    elif a < 60:
        text = f"{round(a / 7)} weeks"
    else:
        text = f"{round(a / 30.4)} months"
    return f"{text} ago" if n > 0 else f"in {text}"


def in_days(n: int) -> date:
    return today() + timedelta(days=n)
