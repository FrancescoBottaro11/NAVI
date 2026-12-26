"""La diagnosi: gli scostamenti si leggono tutti insieme e si cerca l'insieme di cause che li spiega meglio.

Ogni combinazione di al massimo tre guasti è un'ipotesi. Lo scostamento atteso è la somma delle firme, ognuna moltiplicata per la sua
intensità (sconosciuta, a priori attorno a 1). Per ogni ipotesi la probabilità dei dati si calcola in forma chiusa (tutto gaussiano) e la
fiducia in un guasto è la somma delle probabilità delle ipotesi che lo contengono. Così un guasto con segnali doppi (gas caldi) non viene
scambiato per tre, e un consumo alto senza nessun altro segnale porta allo strumento, non al motore.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

import numpy as np

from app.dati.guasti import DI_CILINDRO, DI_MOTORE, SCHEDE
from app.tecnica.grandezze import CANALI, GRANDEZZE

SOGLIA = 0.5  # sotto questa fiducia non si apre una diagnosi
INTENSITA_MEDIA, INTENSITA_SIGMA = 1.0, 0.7
INTENSITA_MINIMA = 0.3  # più leggero di così non è un guasto da segnalare
SIGMA_CILINDRO = {"pmax": 1.3, "pcomp": 1.2, "t_scarico": 7.0}
# Ogni firma è una stima: oltre al rumore, può sbagliare di questa frazione
ERRORE_FIRMA = 0.15


@dataclass
class Trovato:
    guasto: str
    fiducia: float
    intensita: float
    costo_g_kwh: float
    cilindro: int | None = None
    prove: list[dict] = field(default_factory=list)


def _log_evidenza(d: np.ndarray, firme: np.ndarray, sigma: np.ndarray) -> tuple[float, np.ndarray]:
    """Probabilità (log) dei dati con questi guasti, e l'intensità più probabile di ognuno."""
    var = sigma**2
    k = firme.shape[0]
    if k:
        var = var + ((ERRORE_FIRMA * firme) ** 2).sum(0)
    r = d - INTENSITA_MEDIA * firme.sum(0) if k else d
    base = -0.5 * np.sum(np.log(2 * np.pi * var))
    if not k:
        return float(base - 0.5 * np.sum(r**2 / var)), np.empty(0)
    # Woodbury: covarianza = diag(var) + s² FᵀF
    a = np.eye(k) / INTENSITA_SIGMA**2 + (firme / var) @ firme.T
    b = (firme / var) @ r
    delta = np.linalg.solve(a, b)
    _, logdet = np.linalg.slogdet(a * INTENSITA_SIGMA**2)
    return float(base - 0.5 * logdet - 0.5 * (np.sum(r**2 / var) - b @ delta)), INTENSITA_MEDIA + delta


def osservabile(guasto: str, canali) -> bool:
    """Con le grandezze misurate si può davvero riconoscere questo guasto? Serve almeno metà del suo «peso» nella firma."""
    peso = {k: (v / GRANDEZZE[k].sigma) ** 2 for k, v in SCHEDE[guasto].firma.items()}
    totale = sum(peso.values())
    return bool(totale) and sum(v for k, v in peso.items() if k in canali) >= totale / 2


def _prove(scost: dict[str, float], firma: dict[str, float]) -> list[dict]:
    """I segnali che contano di più per questo guasto: si sono mossi davvero, nella direzione attesa."""
    fuori = []
    for k, atteso in firma.items():
        s = scost.get(k)
        if s is None or not atteso or s * atteso <= 0:
            continue
        z = abs(s) / GRANDEZZE[k].sigma
        if z >= 2:
            g = GRANDEZZE[k]
            fuori.append({"chiave": k, "nome": g.nome, "scarto": round(s, max(g.decimali, 1) if g.relativa else g.decimali), "unita": g.unita, "peso": round(min(z, abs(atteso) / g.sigma), 1)})
    return sorted(fuori, key=lambda p: -p["peso"])[:5]


def diagnosi_motore(scost: dict[str, float], scala: float = 1.0) -> list[Trovato]:
    """`scala`: a carico basso le pressioni e le cadute di pressione si muovono in proporzione all'aria che passa."""
    canali = [c for c in CANALI if c in scost]
    if len(canali) < 3:
        return []
    d = np.array([scost[c] for c in canali])
    possibili = [i for i, s in enumerate(DI_MOTORE) if osservabile(s.codice, canali)]
    sigma = np.array([GRANDEZZE[c].sigma for c in canali])
    scalati = {"pmax", "pcomp", "pscav", "dp_refrigerante", "dp_filtro", "contropressione"}
    f = np.array([[s.firma.get(c, 0.0) * (scala if c in scalati else 1.0) for c in canali] for s in DI_MOTORE])
    pi = np.array([s.frequenza for s in DI_MOTORE])
    log_pi, log_no = np.log(pi), np.log(1 - pi)
    ipotesi, punti, intens = [], [], []
    for quanti in range(4):
        for combo in combinations(possibili, quanti):
            idx = list(combo)
            ev, a = _log_evidenza(d, f[idx], sigma)
            if quanti and a.min() < INTENSITA_MINIMA:
                continue
            ipotesi.append(idx)
            punti.append(ev + log_no.sum() + (log_pi - log_no)[idx].sum())
            intens.append(a)
    p = np.exp(np.array(punti) - max(punti))
    p /= p.sum()
    trovati = []
    for i, s in enumerate(DI_MOTORE):
        con = [(p[j], intens[j][h.index(i)]) for j, h in enumerate(ipotesi) if i in h]
        if not con:
            continue
        fiducia = sum(q for q, _ in con)
        if fiducia >= SOGLIA:
            a = sum(q * v for q, v in con) / fiducia
            if prove := _prove(scost, s.firma):  # senza un segnale chiaro non si accusa nessuno
                trovati.append(Trovato(s.codice, float(min(fiducia, 0.99)), float(a), float(a * s.firma.get("sfoc", 0.0)), prove=prove))
    return sorted(trovati, key=lambda t: -t.costo_g_kwh)


def diagnosi_cilindri(cilindri: list[dict]) -> list[Trovato]:
    """Ogni cilindro contro la mediana degli altri: così un difetto comune a tutti non si confonde con quello di uno solo."""
    if len(cilindri) < 4:
        return []
    trovati = []
    for c in cilindri:
        scarti = {}
        for k in SIGMA_CILINDRO:
            altri = [x[k] for x in cilindri if x is not c and x.get(k) is not None]
            if c.get(k) is not None and len(altri) >= 3:
                scarti[k] = c[k] - float(np.median(altri))
        if len(scarti) < 2:
            continue
        chiavi = list(scarti)
        d, sigma = np.array([scarti[k] for k in chiavi]), np.array([SIGMA_CILINDRO[k] for k in chiavi])
        ev0, _ = _log_evidenza(d, np.empty((0, len(d))), sigma)
        punti, dati = [ev0 + np.log(1 - sum(s.frequenza for s in DI_CILINDRO) / 4)], [(None, 0.0)]
        for s in DI_CILINDRO:
            ev, a = _log_evidenza(d, np.array([[s.firma_cilindro[k] for k in chiavi]]), sigma)
            if a[0] >= 0.4:
                punti.append(ev + np.log(s.frequenza / 4))
                dati.append((s, float(a[0])))
        p = np.exp(np.array(punti) - max(punti))
        p /= p.sum()
        j = int(np.argmax(p))
        s, a = dati[j]
        if s is None or p[j] < SOGLIA:
            continue
        nomi = {"pmax": ("Pressione massima", "bar", 1), "pcomp": ("Pressione di compressione", "bar", 1), "t_scarico": ("Temperatura dei gas", "°C", 0)}
        prove = [
            {"chiave": k, "nome": nomi[k][0], "scarto": round(v, nomi[k][2]), "unita": nomi[k][1], "peso": round(abs(v) / SIGMA_CILINDRO[k], 1)}
            for k, v in scarti.items() if abs(v) > 2 * SIGMA_CILINDRO[k]
        ]
        trovati.append(Trovato(s.codice, float(min(p[j], 0.99)), a, a * s.firma.get("sfoc", 0.0), c["n"], sorted(prove, key=lambda q: -q["peso"])))
    return sorted(trovati, key=lambda t: -t.costo_g_kwh)


def gravita(t: Trovato) -> str:
    if SCHEDE[t.guasto].famiglia == "misura":
        return "media"
    return "alta" if t.costo_g_kwh >= 1.8 or t.guasto == "valvola_scarico" else "media" if t.costo_g_kwh >= 0.6 else "bassa"
