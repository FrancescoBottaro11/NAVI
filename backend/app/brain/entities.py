"""What a sentence says precisely: at which load, by when, at what price, which cylinder, which quantity."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from app.brain.text import contains, normalize
from app.clock import MONTHS, WEEKDAYS

NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12}
_WEEKDAYS = [d.lower() for d in WEEKDAYS]
_MONTHS = [m.lower() for m in MONTHS]
_SHORT = [m[:3] for m in _MONTHS]
# "may" is also a verb: as a month it needs a preposition or a day next to it
_MONTH = "(?:" + "|".join(_MONTHS) + "|" + "|".join(s for s in _SHORT if s != "may") + "|sept)"
_N = r"(?:\d+|a|an|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + ")"


def _int(t: str) -> int:
    return int(t) if t.isdigit() else 1 if t in ("a", "an") else NUMBERS[t]


def _month(t: str) -> int:
    return _SHORT.index(t[:3]) + 1


def number(t: str) -> float | None:
    """"1,250" → 1250, "171.4" → 171.4, "171,4" (European decimal) → 171.4."""
    t = t.strip()
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", t):
        t = t.replace(",", "")
    t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


# -------------------------------------------------------------------------------------------------------------------- load


def load(text: str) -> float | None:
    """The power the engine runs at, as a fraction: "at 75%", "half load", "three-quarters load", "60% MCR"."""
    t = normalize(text).replace("-", " ")
    if contains(t, "full load", "full power", "maximum power", "full ahead", "maximum load", "max load"):
        return 1.0
    if contains(t, "half load", "half power"):
        return 0.5
    if contains(t, "three quarters", "three quarter load", "3/4 load", "3/4 power"):
        return 0.75
    if contains(t, "quarter load", "quarter power", "1/4 load"):
        return 0.25
    m = re.search(r"(?:\b(?:at|to|load|power)\s+(?:of\s+)?|^)(\d{2,3})(?:\.\d+)?\s*(?:%|percent|per cent)", t)
    if m is None:
        m = re.search(r"\b(?:load|power|mcr)\s+(?:of\s+|at\s+)?(\d{2,3})\b(?!\s*(?:dollars|euros?|usd|eur|\$|€|kw|mw|days))", t)
    if m is None:
        m = re.search(r"\b(\d{2,3})\s*(?:%|percent|per cent)\s*(?:of\s+)?(?:load|power|mcr)", t)
    if m is None:
        return None
    v = int(m.group(1))
    return v / 100 if 15 <= v <= 110 else None


# ------------------------------------------------------------------------------------------------------------------- dates


def _next(today: date, weekday: int, *, today_ok: bool = False) -> date:
    n = (weekday - today.weekday()) % 7
    return today + timedelta(days=n if n or today_ok else 7)


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _plus_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    year, month = d.year + m // 12, m % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _valid(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _upcoming(today: date, month: int, day: int) -> date | None:
    d = _valid(today.year, month, day)
    return _valid(today.year + 1, month, day) if d is not None and d < today else d


def due_date(text: str, today: date) -> date | None:
    """A deadline said in words. A date without a year that is already past belongs to next year. Numeric dates are day/month."""
    t = normalize(text)
    if m := re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t):
        return _valid(int(m[1]), int(m[2]), int(m[3]))
    if m := re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b(?!\s*(?:load|power))", t):
        day, month = int(m[1]), int(m[2])
        if m[3]:
            year = int(m[3])
            return _valid(year + 2000 if year < 100 else year, month, day)
        if 1 <= month <= 12 and t[m.start():m.end()] not in ("3/4", "1/4", "1/2"):
            return _upcoming(today, month, day)
    day_n = r"(\d{1,2})(?:st|nd|rd|th)?"
    if m := re.search(rf"\b({_MONTH}|may)\s+{day_n}\b(?:\s+(\d{{4}}))?", t):
        month, day = _month(m[1]), int(m[2])
        return _valid(int(m[3]), month, day) if m[3] else _upcoming(today, month, day)
    if m := re.search(rf"\b{day_n}\s+(?:of\s+)?({_MONTH}|may)\b(?:\s+(\d{{4}}))?", t):
        month, day = _month(m[2]), int(m[1])
        return _valid(int(m[3]), month, day) if m[3] else _upcoming(today, month, day)
    if contains(t, "day after tomorrow"):
        return today + timedelta(days=2)
    if contains(t, "tomorrow"):
        return today + timedelta(days=1)
    if contains(t, "today", "tonight", "end of the day", "end of day"):
        return today
    if m := re.search(rf"\b(?:in|within|after)\s+({_N})\s+(day|week|month|year)s?\b", t):
        n = _int(m[1])
        if m[2] == "day":
            return today + timedelta(days=n)
        if m[2] == "week":
            return today + timedelta(weeks=n)
        return _plus_months(today, n if m[2] == "month" else 12 * n)
    if contains(t, "end of month", "end of the month", "month end"):
        return _month_end(today.year, today.month)
    if contains(t, "end of year", "end of the year", "year end"):
        return date(today.year, 12, 31)
    if contains(t, "weekend", "end of the week", "end of week"):
        return _next(today, 4 if "end of" in t else 5, today_ok=True)
    if contains(t, "next month"):
        d = _plus_months(today.replace(day=1), 1)
        return _month_end(d.year, d.month)
    if contains(t, "next week"):
        return _next(today, 0) + timedelta(days=4)
    if contains(t, "this week"):
        return _next(today, 4, today_ok=True)
    for i, name in enumerate(_WEEKDAYS):
        if contains(t, name):
            return _next(today, i)
    if m := re.search(rf"\b(?:by|in|before|for|until|to)\s+(?:the\s+)?(?:end of\s+)?({_MONTH}|may)\b", t):
        month = _month(m[1])
        return _month_end(today.year if month >= today.month else today.year + 1, month)
    return None


def months_back(text: str) -> int | None:
    """The period to look at: "last 6 months", "over the last year"."""
    t = normalize(text)
    if m := re.search(rf"\b(?:last|past)\s+({_N})?\s*(day|week|month|year)s?\b", t):
        n = _int(m[1]) if m[1] else 1
        if m[2] == "year":
            return 12 * n
        if m[2] == "month":
            return n
        return max(1, round(n * (7 if m[2] == "week" else 1) / 30))
    if contains(t, "this year", "in a year", "one year", "a year"):
        return 12
    return None


# ---------------------------------------------------------------------------------------------------------- other entities


def cylinder(text: str) -> int | None:
    t = normalize(text)
    if m := re.search(r"\b(?:cylinder|cyl)\s*(?:n|no|number|#)?\s*#?\s*(\d{1,2})\b", t):
        return int(m[1])
    words_ = "|".join(n for n, v in NUMBERS.items() if 1 <= v <= 12)
    if m := re.search(rf"\b(?:cylinder|cyl)\s+(?:number\s+)?({words_})\b", t):
        return NUMBERS[m[1]]
    if m := re.search(r"\b(" + "|".join(ORDINALS) + r")\s+cyl(?:inder)?\b", t):
        return ORDINALS[m[1]]
    if m := re.search(r"(?:\b|#)(\d{1,2})(?:st|nd|rd|th)?\s+cyl(?:inder)?\b", t):
        return int(m[1])
    return None


FUEL_WORDS = {
    "VLSFO": ("vlsfo", "low sulphur", "low sulfur", "bunker"),
    "HSFO": ("hsfo", "hfo", "ifo", "ifo380", "ifo 380", "heavy fuel", "heavy fuel oil", "high sulphur", "high sulfur"),
    "MGO": ("mgo", "gasoil", "gas oil", "marine gas oil", "marine diesel", "mdo"),
    "LNG": ("lng", "natural gas", "liquefied natural gas"),
}


def fuel(text: str) -> str | None:
    t = normalize(text)
    for code, names in FUEL_WORDS.items():
        if contains(t, *names):
            return code
    return None


_PRICE = re.compile(
    r"(?:\$|usd|€|eur)\s*(\d+(?:[.,]\d+)*)|(\d+(?:[.,]\d+)*)\s*(?:\$|usd|dollars?|euros?|eur|€)|\b(?:at|to|is|costs?|now)\s+(\d{2,4}(?:\.\d+)?)\b"
    r"(?!\s*(?:%|percent|bar|degrees|kw|rpm|days|knots|weeks|months|g/kwh))"
)


def price(text: str) -> float | None:
    m = _PRICE.search(normalize(text))
    return number(next(g for g in m.groups() if g)) if m else None


def currency(text: str) -> str | None:
    t = normalize(text)
    if "€" in t or contains(t, "euro", "euros", "eur"):
        return "EUR"
    if "$" in t or contains(t, "dollar", "dollars", "usd"):
        return "USD"
    return None


def priority(text: str) -> str | None:
    t = normalize(text)
    if contains(t, "low priority", "not urgent", "no rush", "when convenient"):
        return "low"
    if contains(t, "medium priority", "normal priority", "priority to medium"):
        return "medium"
    if contains(t, "urgent", "urgently", "high priority", "priority to high", "asap", "as soon as possible", "immediately", "important"):
        return "high"
    if contains(t, "priority to low"):
        return "low"
    return None


def location(text: str) -> str | None:
    t = normalize(text)
    if contains(t, "dry dock", "drydock", "dry docking", "shipyard", "yard"):
        return "dry_dock"
    if contains(t, "in port", "at port", "port call", "alongside", "at berth"):
        return "in_port"
    if contains(t, "at sea", "underway", "during the voyage"):
        return "at_sea"
    return None


# Measured quantities and what people call them
QUANTITY_WORDS: dict[str, tuple[str, ...]] = {
    "sfoc": ("sfoc", "specific consumption", "specific fuel consumption", "consumption", "fuel consumption", "g/kwh", "bsfc"),
    "pmax": ("pmax", "p max", "peak pressure", "peak firing pressure", "maximum pressure", "firing pressure"),
    "pcomp": ("pcomp", "p comp", "compression pressure", "compression"),
    "pscav": ("pscav", "p scav", "scavenge", "scavenge pressure", "scavenge air pressure", "boost pressure", "air pressure"),
    "t_exh": ("exhaust temperature", "exhaust temperatures", "exhaust gas", "exhaust", "gas temperature"),
    "tc_speed": ("turbo speed", "turbocharger speed", "tc speed", "turbo rpm"),
    "dp_cooler": ("pressure drop", "cooler pressure drop", "cooler dp", "delta p"),
    "cooler_temp": ("scavenge air temperature", "air temperature"),
    "load": ("load", "power"),
    "cost": ("waste", "cost", "costs", "spend", "money"),
    "speed": ("speed", "knots"),
    "slip": ("hull", "slip", "speed loss"),
}


def quantity(text: str) -> str | None:
    """The quantity named; if more than one, the most specific (longest phrase) wins."""
    t = normalize(text)
    found = [(len(p), k) for k, phrases in QUANTITY_WORDS.items() for p in phrases if contains(t, p)]
    return max(found)[1] if found else None
