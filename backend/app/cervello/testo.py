"""Testo italiano ridotto all'osso: minuscole, senza accenti, parole ridotte alla radice, tolleranza agli errori di battitura."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_RX_APOSTROFI = re.compile(r"[’`´]")
_RX_ALTRO = re.compile(r"[^\w\s'%$€/.,:°+-]")
_RX_PUNTI = re.compile(r"(?<!\d)[.,:](?!\d)|(?<=\d)[.,:](?!\d)|(?<!\d)[.,:](?=\d)")
_RX_SPAZI = re.compile(r"\s+")

# Parole che non dicono nulla da sole: si tolgono quando si confrontano argomenti
VUOTE = frozenset(
    "a ad al allo alla ai agli alle da dal dallo dalla dai dagli dalle di del dello della dei degli delle d in nel nello nella nei negli nelle "
    "su sul sullo sulla sui sugli sulle con per tra fra il lo la i gli le l un uno una e ed o od ma se che chi cui non si ci mi ti vi ne "
    "questo questa questi queste quello quella quelli quelle sono sei siamo ho hai ha hanno abbiamo e' era essere avere fare fa fai mia mio "
    "me te lui lei loro noi voi come dove quando piu meno molto poco anche ancora gia poi ora adesso qui li la' po puoi puo vorrei voglio "
    "per favore grazie ciao navi".split()
)


def senza_accenti(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=4096)
def normalizza(testo: str) -> str:
    """Minuscole, senza accenti, apostrofi uguali, punteggiatura tolta (ma i numeri restano interi: «171,4», «3/4», «75%»)."""
    t = senza_accenti(_RX_APOSTROFI.sub("'", (testo or "").lower()))
    t = t.replace("′", "'").replace("₂", "2")
    t = _RX_ALTRO.sub(" ", t)
    t = _RX_PUNTI.sub(" ", t)
    t = re.sub(r"\b(l|un|dell|all|dall|nell|sull|d|c|quest|quell|dov|com|cos|qual|quant|s|m|t|po)'", r"\1' ", t)
    return _RX_SPAZI.sub(" ", t).strip()


def parole(testo: str) -> list[str]:
    return [p.strip(".,:'-/") for p in normalizza(testo).split() if p.strip(".,:'-/")]


@lru_cache(maxsize=8192)
def radice(parola: str) -> str:
    """Radice grezza: «iniettori» e «iniettore» → «iniettor», «consumano» e «consuma» → «consum»."""
    p = parola
    if len(p) <= 3 or p[0].isdigit():
        return p
    for fine in ("mente", "zioni", "zione", "ando", "endo", "iamo", "ate", "ete", "ite", "ano", "ono", "are", "ere", "ire", "ato", "ata", "ati", "uto", "uta", "uti",
                 "ute", "ito", "ita", "iti", "che", "chi", "ghe", "ghi", "ie", "io", "ia", "ii"):
        if p.endswith(fine) and len(p) - len(fine) >= 4:
            base = p[: -len(fine)]
            return base + ("zion" if fine in ("zioni", "zione") else {"che": "c", "chi": "c", "ghe": "g", "ghi": "g"}.get(fine, ""))
    return p[:-1] if p[-1] in "aeiou" else p


def radici(testo: str) -> list[str]:
    return [radice(p) for p in parole(testo) if p not in VUOTE]


def distanza(a: str, b: str, massimo: int = 2) -> int:
    """Quante lettere cambiano (scambi compresi). Si ferma appena supera `massimo`."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > massimo:
        return massimo + 1
    prima2: list[int] = []
    prima = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        ora = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            ora[j] = min(prima[j] + 1, ora[j - 1] + 1, prima[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                ora[j] = min(ora[j], prima2[j - 2] + 1)
        if min(ora) > massimo:
            return massimo + 1
        prima2, prima = prima, ora
    return prima[-1]


def somiglia(parola: str, bersaglio: str) -> bool:
    """La stessa parola scritta un po' male: una lettera sbagliata fino a 7 lettere, due oltre. Le parole corte devono essere uguali."""
    if parola == bersaglio:
        return True
    n = len(bersaglio)
    if n < 5 or parola[:1] != bersaglio[:1] and n < 7:
        return False
    tolleranza = 1 if n <= 7 else 2
    return distanza(parola, bersaglio, tolleranza) <= tolleranza


def contiene(testo_norm: str, *frasi: str) -> bool:
    """Una delle frasi (già normalizzate) compare a parole intere."""
    t = f" {testo_norm} "
    return any(f" {f} " in t for f in frasi)
