"""Il motore simulato delle navi dimostrative: fa la parte del motore vero quando non ce n'è uno.

`Motore.simulazione` contiene com'è fatto «davvero» (coefficienti diversi dal gemello, guasti nascosti). Non esce mai da qui: né
l'interfaccia né il modello lo vedono. Tutto ciò che produce è segnato come simulato.
"""

from __future__ import annotations

import math

import numpy as np

from app import models
from app.dati.guasti import SCHEDE
from app.tecnica import iso
from app.tecnica.curve import CurvaBanco
from app.tecnica.gemello import Problema, effetti, leve
from app.tecnica.grandezze import CANALI, GRANDEZZE

SCALATI = {"pmax", "pcomp", "pscav", "dp_refrigerante", "dp_filtro", "contropressione"}
RUMORE = 0.35  # frazione di sigma: gli strumenti sono coerenti con sé stessi, sigma copre anche altro


def scala_carico(curva: CurvaBanco, carico: float) -> float:
    alto = curva.a("pscav", 0.75) or 1
    return float(np.clip((curva.a("pscav", carico) or alto) / alto, 0.4, 1.4))


def _scarti_guasti(sim: dict, scala: float) -> dict[str, float]:
    d = dict.fromkeys(CANALI, 0.0)
    rng = np.random.default_rng(int(sim.get("seme", 0)) + 99)
    distorsione = {k: rng.normal(1.0, 0.08) for k in CANALI}  # nessun guasto vero segue alla lettera la sua scheda
    for g in sim.get("guasti", []):
        for k, v in SCHEDE[g["codice"]].firma.items():
            d[k] += v * g["intensita"] * distorsione[k] * (scala if k in SCALATI else 1.0)
    return d


def stato_vero(m: models.Motore, carico: float, regolazioni: dict) -> dict[str, float]:
    """Valori ISO veri, senza rumore."""
    curva, sim = CurvaBanco(m.prova_banco), m.simulazione or {}
    base = curva.tutto(carico)
    d = _scarti_guasti(sim, scala_carico(curva, carico))
    insieme = leve(m.costruttore, m.controllo)
    x = np.array([[float(regolazioni.get(v.chiave, 0.0)) for v in insieme]])
    e = effetti(x, insieme, carico, base["pscav"], sim.get("coeff"), deriva=min(d["pmax"], 0.0))
    fuori = dict(base)
    for k in CANALI:
        scarto = d[k] + float(e.get(k, [0.0])[0] if k in e else 0.0)
        fuori[k] = base[k] * (1 + scarto / 100) if GRANDEZZE[k].relativa else base[k] + scarto
    fuori["nox"] = base["nox"] + float(e["nox"][0]) + 0.1 * d["pmax"]
    return fuori


def misura(m: models.Motore, carico: float, regolazioni: dict, ambiente: dict, seme: int) -> tuple[dict, list[dict]]:
    """Quello che leggerebbero gli strumenti di bordo: (valori, cilindri)."""
    rng = np.random.default_rng(seme)
    vero = stato_vero(m, carico, regolazioni)
    for k in CANALI:
        s = GRANDEZZE[k].sigma * RUMORE
        vero[k] += rng.normal(0, s) * (vero[k] / 100 if GRANDEZZE[k].relativa else 1.0)
    letto = iso.da_iso({k: vero[k] for k in CANALI}, ambiente)
    fisso = np.random.default_rng(int((m.simulazione or {}).get("seme", 0)) + 7)
    cilindri = []
    for n in range(1, m.cilindri + 1):
        c = {
            "n": n, "pmax": letto["pmax"] + fisso.normal(0, 0.5) + rng.normal(0, 0.35), "pcomp": letto["pcomp"] + fisso.normal(0, 0.4) + rng.normal(0, 0.3),
            "t_scarico": letto["t_scarico"] + fisso.normal(0, 3) + rng.normal(0, 1.5),
        }
        for g in (m.simulazione or {}).get("guasti", []):
            if g.get("cilindro") == n:
                for k, v in (SCHEDE[g["codice"]].firma_cilindro or {}).items():
                    c[k] += v * g["intensita"]
        cilindri.append({k: round(v, 1) if k != "n" else v for k, v in c.items()})
    potenza = m.mcr_kw * carico
    # medie dai cilindri, come fanno gli strumenti veri
    for k in ("pmax", "pcomp", "t_scarico"):
        letto[k] = float(np.mean([c[k] for c in cilindri]))
    valori = {k: round(float(v), 3 if k in ("pscav",) else 2) for k, v in letto.items()}
    valori |= {"potenza_kw": round(potenza), "giri": round(m.mcr_giri * carico ** (1 / 3), 1), "consumo_kg_h": round(letto["sfoc"] * potenza / 1000, 1)}
    return valori, cilindri


def valuta(m: models.Motore, problema: Problema, seme: int):
    """La prova a bordo per l'ottimizzatore: coppia prima/dopo mediata, quindi con meno rumore di una lettura singola."""
    rng = np.random.default_rng(seme)
    s = problema.stato
    rif = stato_vero(m, problema.carico, {})

    def f(x: np.ndarray):
        v = stato_vero(m, problema.carico, problema.dizionario(x))
        e = {k: np.array([v[k] - rif[k]]) for k in ("sfoc", "pmax", "pcomp", "nox", "t_prima_turbina")}
        e["giri_turbo"] = np.array([(v["giri_turbo"] / rif["giri_turbo"] - 1) * 100])
        y, c = problema.da_effetti(e)
        return float(np.ravel(y)[0]) + rng.normal(0, 0.18), {
            k.chiave: float(np.ravel(c[k.chiave])[0]) + rng.normal(0, k.rumore) for k in problema.vincoli
        }

    _ = s
    return f


def ambiente(giorno_anno: int, lat: float, seme: int) -> dict:
    """Aria e acqua del mare secondo latitudine e stagione."""
    rng = np.random.default_rng(seme)
    stagione = math.cos((giorno_anno - 200) / 365 * 2 * math.pi) * (1 if lat >= 0 else -1)
    acqua = 29 - 0.32 * max(abs(lat) - 8, 0) + stagione * min(abs(lat), 45) * 0.12
    return {
        "t_acqua": round(float(np.clip(acqua + rng.normal(0, 1), 5, 32)), 1), "t_aria": round(float(np.clip(acqua + 6 + rng.normal(0, 2), 12, 43)), 1),
        "p_ambiente": round(float(1012 + rng.normal(0, 5))),
    }
