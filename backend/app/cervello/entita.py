"""Quello che una frase dice con precisione: a che carico, entro quando, a che prezzo, quale cilindro, quale grandezza."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from app.cervello.testo import contiene, normalizza
from app.tempo import GIORNI, MESI

NUMERI = {
    "zero": 0, "un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10,
    "undici": 11, "dodici": 12, "quindici": 15, "venti": 20, "trenta": 30, "quaranta": 40, "cinquanta": 50, "sessanta": 60, "settanta": 70,
    "settantacinque": 75, "ottanta": 80, "ottantacinque": 85, "novanta": 90, "cento": 100,
}
ORDINALI = {
    "primo": 1, "secondo": 2, "terzo": 3, "quarto": 4, "quinto": 5, "sesto": 6, "settimo": 7, "ottavo": 8, "nono": 9, "decimo": 10, "undicesimo": 11, "dodicesimo": 12,
    "prima": 1, "seconda": 2, "terza": 3, "quarta": 4, "quinta": 5, "sesta": 6,
}
_GIORNI = [normalizza(g) for g in GIORNI]
_N = r"(?:\d+|" + "|".join(sorted(NUMERI, key=len, reverse=True)) + ")"


def _num(t: str) -> int:
    return int(t) if t.isdigit() else NUMERI[t]


def numero(t: str) -> float | None:
    """«1.250» → 1250, «171,4» → 171.4, «0.5» → 0.5."""
    t = t.strip()
    if re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})+(?:,\d+)?", t):
        t = t.replace(".", "")
    t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------------------------ carico


def carico(testo: str) -> float | None:
    """La potenza a cui lavora il motore, come frazione: «al 75%», «a mezzo carico», «a tre quarti», «a pieno carico»."""
    t = normalizza(testo)
    if contiene(t, "pieno carico", "piena potenza", "a tutta forza", "a manetta", "potenza massima", "massimo carico"):
        return 1.0
    if contiene(t, "mezzo carico", "meta carico", "meta potenza", "mezza potenza"):
        return 0.5
    if contiene(t, "tre quarti", "3/4"):
        return 0.75
    if contiene(t, "un quarto", "1/4"):
        return 0.25
    m = re.search(r"(?:\b(?:al|del|a|sul|di|il|carico|potenza|load)\s+|^)(\d{2,3})(?:[.,]\d+)?\s*(?:%|per cento|percento)", t)
    if m is None:
        m = re.search(r"\b(?:carico|load|potenza)\s+(?:del\s+|al\s+|di\s+)?(\d{2,3})\b(?!\s*(?:dollari|euro|usd|eur|\$|€|kw|mw|giorni))", t)
    if m is None:
        m = re.search(r"\b(\d{2,3})\s*(?:%|per cento|percento)\s*(?:di\s+)?(?:carico|potenza|mcr|load)", t)
    if m is None:
        parola = re.search(r"\bal (" + "|".join(n for n in NUMERI if NUMERI[n] >= 20) + r") per cento\b", t)
        return NUMERI[parola.group(1)] / 100 if parola else None
    v = int(m.group(1))
    return v / 100 if 15 <= v <= 110 else None


# -------------------------------------------------------------------------------------------------------------------- date


def _prossimo(oggi: date, giorno: int, *, anche_oggi: bool = False) -> date:
    n = (giorno - oggi.weekday()) % 7
    return oggi + timedelta(days=n if n or anche_oggi else 7)


def _fine_mese(anno: int, mese: int) -> date:
    return date(anno, mese, calendar.monthrange(anno, mese)[1])


def _piu_mesi(d: date, n: int) -> date:
    m = d.month - 1 + n
    anno, mese = d.year + m // 12, m % 12 + 1
    return date(anno, mese, min(d.day, calendar.monthrange(anno, mese)[1]))


def data(testo: str, oggi: date) -> date | None:
    """Una scadenza detta a parole. Una data senza anno già passata è dell'anno prossimo."""
    t = normalizza(testo)
    if m := re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t):
        return _valida(int(m[1]), int(m[2]), int(m[3]))
    if m := re.search(r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b(?!\s*(?:bar|g|\$|€|dollari|euro|%|nodi|gradi))", t):
        g, me = int(m[1]), int(m[2])
        if m[3]:
            a = int(m[3])
            return _valida(a + 2000 if a < 100 else a, me, g)
        if 1 <= me <= 12 and "/" in m[0]:
            return _futura(oggi, me, g)
    if m := re.search(r"\b(\d{1,2}|primo)(?:°|o)?\s+(" + "|".join(MESI) + r")(?:\s+(\d{4}))?\b", t):
        g = 1 if m[1] == "primo" else int(m[1])
        me = MESI.index(m[2]) + 1
        return _valida(int(m[3]), me, g) if m[3] else _futura(oggi, me, g)
    if contiene(t, "dopodomani"):
        return oggi + timedelta(days=2)
    if contiene(t, "domani"):
        return oggi + timedelta(days=1)
    if contiene(t, "oggi", "stasera", "in giornata", "entro oggi"):
        return oggi
    if m := re.search(rf"\b(?:tra|fra|entro|in|di|ogni|per)\s+({_N})\s+(giorn[oi]|settiman[ae]|mes[ei]|ann[oi])\b", t):
        n = _num(m[1])
        if m[2].startswith("giorn"):
            return oggi + timedelta(days=n)
        if m[2].startswith("settiman"):
            return oggi + timedelta(weeks=n)
        return _piu_mesi(oggi, n if m[2].startswith("mes") else 12 * n)
    if contiene(t, "fine mese", "la fine del mese", "fine del mese"):
        return _fine_mese(oggi.year, oggi.month)
    if contiene(t, "fine anno", "la fine dell' anno", "fine dell' anno"):
        return date(oggi.year, 12, 31)
    if contiene(t, "fine settimana", "weekend"):
        return _prossimo(oggi, 5, anche_oggi=True)
    if contiene(t, "mese prossimo", "prossimo mese", "il mese che viene"):
        d = _piu_mesi(oggi.replace(day=1), 1)
        return _fine_mese(d.year, d.month)
    if contiene(t, "settimana prossima", "prossima settimana", "la settimana che viene"):
        return _prossimo(oggi, 0) + timedelta(days=4)
    if contiene(t, "questa settimana", "in settimana"):
        return _prossimo(oggi, 4, anche_oggi=True)
    for i, g in enumerate(_GIORNI):
        if contiene(t, g):
            d = _prossimo(oggi, i)
            return d + timedelta(days=7) if re.search(rf"\b{g} (?:prossimo|della settimana prossima)\b", t) and (d - oggi).days < 3 else d
    if m := re.search(r"\b(?:a|ad|entro|per|in|di)\s+(?:fine\s+)?(" + "|".join(MESI) + r")\b", t):
        me = MESI.index(m[1]) + 1
        anno = oggi.year if me >= oggi.month else oggi.year + 1
        return _fine_mese(anno, me)
    return None


def _valida(anno: int, mese: int, giorno: int) -> date | None:
    try:
        return date(anno, mese, giorno)
    except ValueError:
        return None


def _futura(oggi: date, mese: int, giorno: int) -> date | None:
    d = _valida(oggi.year, mese, giorno)
    return _valida(oggi.year + 1, mese, giorno) if d is not None and d < oggi else d


def mesi_indietro(testo: str) -> int | None:
    """Il periodo da guardare: «ultimi 6 mesi», «nell'ultimo anno», «da giugno»."""
    t = normalizza(testo)
    if m := re.search(rf"\bultim[iaeo]\s+({_N})?\s*(giorn[oi]|settiman[ae]|mes[ei]|ann[oi])\b", t):
        n = _num(m[1]) if m[1] else 1
        if m[2].startswith("ann"):
            return 12 * n
        if m[2].startswith("mes"):
            return n
        return max(1, round(n * (7 if m[2].startswith("settiman") else 1) / 30))
    if contiene(t, "ultimo anno", "quest' anno", "nell' anno", "in un anno", "un anno"):
        return 12
    return None


# ------------------------------------------------------------------------------------------------------------ altre entità


def cilindro(testo: str) -> int | None:
    t = normalizza(testo)
    if m := re.search(r"\b(?:cilindro|cilindri|cil|cyl|cylinder)\s*(?:n|nr|numero|no)?\s*(\d{1,2})\b", t):
        return int(m[1])
    if m := re.search(r"\b(?:cilindro|cil)\s+(" + "|".join(n for n in NUMERI if 1 <= NUMERI[n] <= 12 and n not in ("un", "una")) + r")\b", t):
        return NUMERI[m[1]]
    if m := re.search(r"\b(" + "|".join(ORDINALI) + r")\s+cilindro\b", t):
        return ORDINALI[m[1]]
    if m := re.search(r"\b(\d{1,2})(?:o|°)?\s+cilindro\b", t):
        return int(m[1])
    return None


CARBURANTI = {
    "VLSFO": ("vlsfo", "basso zolfo", "low sulphur", "olio combustibile", "bunker"),
    "HSFO": ("hfo", "ifo", "ifo380", "ifo 380", "olio pesante", "nafta pesante", "alto zolfo", "hsfo"),
    "MGO": ("mgo", "gasolio", "marine gas oil", "diesel marino", "mdo"),
    "GNL": ("lng", "gnl", "gas naturale", "metano liquido"),
}


def carburante(testo: str) -> str | None:
    t = normalizza(testo)
    for sigla, nomi in CARBURANTI.items():
        if contiene(t, *nomi):
            return sigla
    return None


_RX_PREZZO = re.compile(
    r"(?:\$|usd|€|eur)\s*(\d+(?:[.,]\d+)*)|(\d+(?:[.,]\d+)*)\s*(?:\$|usd|dollari|euro|eur|€)|\b(?:a|di|su|e'|vale|costa)\s+(\d{2,4}(?:[.,]\d+)?)\b"
    r"(?!\s*(?:%|per cento|bar|gradi|kw|giri|giorni|nodi|settimane|mesi|g/kwh))"
)


def prezzo(testo: str) -> float | None:
    m = _RX_PREZZO.search(normalizza(testo))
    return numero(next(g for g in m.groups() if g)) if m else None


def valuta(testo: str) -> str | None:
    t = normalizza(testo)
    if "€" in t or contiene(t, "euro", "eur"):
        return "EUR"
    if "$" in t or contiene(t, "dollari", "dollaro", "usd"):
        return "USD"
    return None


def priorita(testo: str) -> str | None:
    t = normalizza(testo)
    if contiene(t, "urgente", "urgentissimo", "subito", "alta priorita", "priorita alta", "il prima possibile", "appena possibile", "importante"):
        return "alta"
    if contiene(t, "bassa priorita", "priorita bassa", "con calma", "quando capita", "non urgente", "senza fretta"):
        return "bassa"
    if contiene(t, "priorita media", "media priorita", "priorita normale"):
        return "media"
    return None


def luogo(testo: str) -> str | None:
    t = normalizza(testo)
    if contiene(t, "bacino", "in secco", "drydock", "dry dock", "cantiere"):
        return "in bacino"
    if contiene(t, "in porto", "porto", "scalo", "sosta", "ormeggio", "banchina"):
        return "in porto"
    if contiene(t, "in mare", "in navigazione", "durante il viaggio"):
        return "in mare"
    return None


def velocita(testo: str) -> float | None:
    m = re.search(r"(\d{1,2}(?:[.,]\d)?)\s*(?:nodi|nodo|kn|kts|knots)\b", normalizza(testo))
    return numero(m[1]) if m else None


# Grandezze misurate e come le chiama la gente
GRANDEZZE: dict[str, tuple[str, ...]] = {
    "sfoc": ("sfoc", "consumo specifico", "consumi", "consumo", "consuma", "g/kwh", "bsfc", "carburante consumato"),
    "pmax": ("pmax", "p max", "pressione massima", "pressioni massime", "pressione di combustione", "pressione di scoppio", "firing pressure"),
    "pcomp": ("pcomp", "p comp", "pressione di compressione", "compressione"),
    "pscav": ("pscav", "p scav", "pressione di lavaggio", "aria di lavaggio", "pressione dell' aria", "sovralimentazione", "scavenge"),
    "t_scarico": ("temperatura di scarico", "temperature di scarico", "gas di scarico", "scarico", "scarichi", "temperatura dei gas", "exhaust"),
    "giri_turbo": ("giri del turbo", "giri turbo", "velocita del turbo", "giri della turbosoffiante", "giri turbina"),
    "dp_refrigerante": ("caduta di pressione", "delta p", "dp del refrigerante", "dp refrigerante", "pressione persa"),
    "t_lavaggio": ("temperatura dell' aria", "temperatura aria di lavaggio", "temperatura di lavaggio"),
    "carico": ("carico", "potenza"),
    "costo": ("spreco", "sprechi", "costo", "costi", "spesa", "soldi"),
    "velocita": ("velocita", "nodi"),
    "scorrimento": ("carena", "scorrimento", "slip", "speed loss", "perdita di velocita"),
}


def grandezza(testo: str) -> str | None:
    """La grandezza nominata; se sono più di una vince la più specifica (la frase più lunga)."""
    t = normalizza(testo)
    trovate = [(len(f), k) for k, frasi in GRANDEZZE.items() for f in frasi if contiene(t, f)]
    return max(trovate)[1] if trovate else None
