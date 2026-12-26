"""Orologio e date in italiano. Un solo posto per «adesso», così nei test si può fermare."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.config import impostazioni

GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]

_fermo: datetime | None = None


def ferma(quando: datetime | None) -> None:
    """Per i test: ferma l'orologio (None lo fa ripartire)."""
    global _fermo
    _fermo = quando


def ora_utc() -> datetime:
    return _fermo or datetime.now(timezone.utc)


def fuso() -> ZoneInfo:
    return ZoneInfo(impostazioni().fuso)


def locale(quando: datetime) -> datetime:
    return quando.astimezone(fuso())


def oggi() -> date:
    return locale(ora_utc()).date()


def adesso() -> dict:
    """«Adesso» come lo legge il modello."""
    ora = locale(ora_utc())
    return {"data": ora.date().isoformat(), "ora": ora.strftime("%H:%M"), "giorno": GIORNI[ora.weekday()], "fuso": impostazioni().fuso}


def data_estesa(d: date | datetime, *, con_anno: bool | None = None, con_giorno: bool = False) -> str:
    """«5 gennaio», con l'anno se non è quello corrente."""
    g = locale(d).date() if isinstance(d, datetime) else d
    anno = (g.year != oggi().year) if con_anno is None else con_anno
    testo = f"{g.day}{'º' if g.day == 1 else ''} {MESI[g.month - 1]}" + (f" {g.year}" if anno else "")
    return f"{GIORNI[g.weekday()]} {testo}" if con_giorno else testo


def quanto_fa(d: date | datetime) -> str:
    """«oggi», «ieri», «3 giorni fa», «tra 2 settimane»."""
    g = locale(d).date() if isinstance(d, datetime) else d
    n = (oggi() - g).days
    if n == 0:
        return "oggi"
    if n == 1:
        return "ieri"
    if n == -1:
        return "domani"
    a = abs(n)
    if a < 14:
        testo = f"{a} giorni"
    elif a < 60:
        testo = f"{round(a / 7)} settimane"
    else:
        testo = f"{round(a / 30.4)} mesi"
    return f"{testo} fa" if n > 0 else f"tra {testo}"


def fine_giornata(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 23, 59, tzinfo=fuso()).astimezone(timezone.utc)


def inizio_giornata(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=fuso()).astimezone(timezone.utc)


def tra_giorni(n: int) -> date:
    return oggi() + timedelta(days=n)
