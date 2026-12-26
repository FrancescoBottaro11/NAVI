"""La flotta dimostrativa: otto navi inventate, con un anno di dati simulati. Nessuna nave, persona o misura è reale.

Potenze e giri sono quelli di motori che esistono; le curve al banco sono SINTETICHE, con la forma di quelle vere (docs/FONTI.md).
Le date sono relative a oggi e i semi sono fissi: la storia è sempre la stessa.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
from sqlalchemy.orm import Session

from app import models, tempo
from app.tecnica import costi, simulatore

CARICHI = (0.25, 0.5, 0.75, 0.85, 1.0)
_FORMA = {
    "pmax": (0.55, 0.74, 0.92, 0.965, 1.0), "pcomp": (0.42, 0.65, 0.86, 0.92, 1.0), "pscav": (0.36, 0.54, 0.77, 0.86, 1.0),
    "giri_turbo": (0.47, 0.74, 0.91, 0.95, 1.0),
}
_ASSOLUTI = {
    "t_scarico": (252, 268, 292, 306, 345), "t_prima_turbina": (290, 322, 350, 366, 415), "t_dopo_turbina": (228, 222, 214, 218, 246),
    "dp_refrigerante": (40, 95, 160, 185, 225), "dp_filtro": (14, 38, 72, 86, 112), "dt_refrigerante": (3, 5, 8, 9.5, 12),
    "contropressione": (40, 105, 195, 235, 300), "indice": (39, 60, 80, 89, 101), "nox": (15.2, 14.6, 13.4, 13.1, 12.2),
}
_SFOC = (8.6, 1.4, 0.0, 0.6, 4.2)  # g/kWh sopra il punto migliore


def banco(mcr_kw: float, giri: float, sfoc75: float, pmax: float, pcomp: float, pscav: float, turbo: float, camme: bool = False) -> list[dict]:
    punti = []
    for i, c in enumerate(CARICHI):
        p = {"carico": c, "potenza_kw": round(mcr_kw * c), "giri": round(giri * c ** (1 / 3), 1), "sfoc": round(sfoc75 + _SFOC[i], 1)}
        p |= {"pmax": round(pmax * _FORMA["pmax"][i], 1), "pcomp": round(pcomp * _FORMA["pcomp"][i], 1), "pscav": round(pscav * _FORMA["pscav"][i], 2), "giri_turbo": round(turbo * _FORMA["giri_turbo"][i])}
        p |= {k: v[i] for k, v in _ASSOLUTI.items()}
        if camme:  # i motori a camme tengono circa 30 bar fra compressione e scoppio
            p["pmax"] = round(min(p["pcomp"] + 30, pmax), 1)
            p["nox"] = round(p["nox"] + 1.8, 1)
        punti.append(p)
    return punti


def limiti(pmax: float, turbo: float, *, salita: float = 40, nox75: float = 13.4) -> dict:
    return {"pmax": round(pmax + 4), "salita": salita, "t_prima_turbina": 420, "giri_turbo": round(turbo * 1.04), "nox": round(nox75 + 1.4, 1)}


_NAVI = [
    dict(nome="Libeccio", tipo="portacontainer", anno=2014, dwt=142_000, vel=16.5, carb="VLSFO", giorni=265, ue=0.5, direttore="Marta Rinaldi", carico=0.58,
         rotta_nome="Rotterdam → Singapore", av=0.42,
         rotta=[[4, 52], [1.5, 51], [-5.5, 48.8], [-10, 43.5], [-10, 37], [-5.6, 35.95], [3, 37.6], [11, 37.4], [16, 35.8], [25, 34], [32.4, 31.6], [32.6, 29.6], [34.8, 26.5], [39, 20], [42.8, 13.6], [43.5, 12.4], [51, 12.8], [60, 10.5], [73, 7], [80.5, 5.6], [92, 6], [97.5, 5.2], [101, 2.7], [103.8, 1.2]],
         motore=("MAN B&W", "10S90ME-C9", 10, 900, 3260, 51_070, 84, "elettronico", "ABB A185-L", 3, [1, 8, 7, 3, 5, 9, 4, 2, 10, 6]), curva=(165.0, 178, 160, 4.2, 11_200),
         guasti=[("refrigerante_aria", 2.3, 9, None)], seme=11),
    dict(nome="Scirocco", tipo="rinfusiera", anno=2018, dwt=208_000, vel=13.6, carb="VLSFO", giorni=280, ue=0.0, direttore="Paolo Ferri", carico=0.70,
         rotta_nome="Tubarão → Qingdao", av=0.61,
         rotta=[[-40, -20.4], [-30, -26], [-10, -33], [8, -36.5], [20, -36.8], [40, -32], [65, -22], [90, -10], [104, -7], [105.6, -5.9], [107.5, -4], [108.5, 0], [110, 8], [115, 17], [119.5, 23.5], [123, 30], [122.5, 35], [120.5, 36]],
         motore=("MAN B&W", "6G70ME-C9", 6, 700, 3256, 16_800, 77, "elettronico", "MAN TCA77", 2, [1, 5, 3, 4, 2, 6]), curva=(163.5, 180, 155, 4.1, 16_200),
         guasti=[("anticipo_basso", 0.95, 7, None)], seme=23),
    dict(nome="Maestrale", tipo="petroliera", anno=2016, dwt=49_900, vel=12.8, carb="MGO", giorni=235, ue=1.0, direttore="Ilaria Conti", carico=0.72,
         rotta_nome="Augusta → Fos", av=0.55, rotta=[[15.3, 37.1], [15.7, 37.9], [15.6, 38.3], [14.5, 38.9], [12, 39.6], [9.6, 41.3], [8, 41.9], [6, 42.7], [4.9, 43.3]],
         motore=("MAN B&W", "6S50ME-C8", 6, 500, 2000, 8_500, 119, "elettronico", "MAN TCA55", 1, [1, 5, 3, 4, 2, 6]), curva=(168.5, 176, 152, 3.9, 20_500),
         guasti=[("iniettore", 1.25, 3, 4)], seme=37),
    dict(nome="Tramontana", tipo="petroliera", anno=2015, dwt=299_000, vel=12.4, carb="HSFO", giorni=270, ue=0.0, direttore="Sergio Neri", carico=0.62,
         rotta_nome="Ras Tanura → Ningbo", av=0.34,
         rotta=[[50.2, 26.8], [53, 26], [56.5, 26.5], [57.2, 25.2], [61, 23], [68, 14], [76, 7.5], [80.5, 5.6], [92, 6], [97.5, 5.2], [101, 2.7], [104.3, 1.3], [106, 4], [110, 9], [115, 17], [119.5, 23.5], [122.8, 29.2]],
         motore=("MAN B&W", "7S80ME-C9", 7, 800, 3450, 25_190, 72, "elettronico", "ABB A270-L", 2, [1, 7, 2, 5, 4, 3, 6]), curva=(162.0, 171, 148, 3.95, 16_000),
         guasti=[("turbina_sporca", 1.25, 6, None)], seme=41),
    dict(nome="Grecale", tipo="rinfusiera", anno=2017, dwt=81_800, vel=13.2, carb="VLSFO", giorni=255, ue=0.25, direttore="Anna Greco", carico=0.70,
         rotta_nome="Santos → Rotterdam", av=0.48, rotta=[[-46.2, -24.2], [-41, -23.8], [-37, -18], [-33.8, -8], [-31, -2], [-25, 10], [-20, 22], [-15, 35], [-10.5, 43.5], [-5.8, 48.7], [1.5, 50.9], [4, 52]],
         motore=("MAN B&W", "5S60ME-C8", 5, 600, 2400, 9_800, 97, "elettronico", "MAN TCA66", 1, [1, 4, 3, 2, 5]), curva=(166.0, 177, 152, 3.9, 17_800),
         guasti=[], scorr=7.6, seme=53),
    dict(nome="Levante", tipo="portacontainer", anno=2017, dwt=34_500, vel=16.8, carb="VLSFO", giorni=250, ue=0.7, direttore="Luca Moretti", carico=0.68,
         rotta_nome="Valencia → New York", av=0.67, rotta=[[-0.2, 39.4], [-0.3, 37.6], [-3, 36.2], [-5.6, 35.95], [-9.5, 36.3], [-25, 38.5], [-45, 40], [-62, 40.5], [-73.5, 40.4]],
         motore=("MAN B&W", "7S60ME-C8", 7, 600, 2400, 15_600, 105, "elettronico", "ABB A175-L", 2, [1, 7, 2, 5, 4, 3, 6]), curva=(167.0, 178, 154, 4.0, 18_400),
         guasti=[], risolto=("contropressione_alta", 1.3, 8, 4), seme=61),
    dict(nome="Ostro", tipo="chimichiera", anno=2006, dwt=46_200, vel=12.6, carb="HSFO", giorni=225, ue=0.0, direttore="Davide Longo", carico=0.74,
         rotta_nome="Houston → Lagos", av=0.52, rotta=[[-94.6, 29.2], [-90, 27], [-84, 24.2], [-80, 24.8], [-74, 24], [-60, 21], [-40, 15], [-22, 8], [-12, 5], [-4, 4], [3.3, 6.2]],
         motore=("MAN B&W", "6S50MC-C7", 6, 500, 2000, 9_480, 127, "camme", "MAN NA57/T9", 1, [1, 5, 3, 4, 2, 6]), curva=(171.5, 151, 122, 3.55, 15_800),
         guasti=[("fasce_consumate", 1.2, 8, 2), ("fasce_consumate", 1.0, 6, 5)], seme=73),
    dict(nome="Ponente", tipo="rinfusiera", anno=2020, dwt=180_500, vel=13.8, carb="VLSFO", giorni=275, ue=0.0, direttore="Chiara Villa", carico=0.68,
         rotta_nome="Port Hedland → Kashima", av=0.38, rotta=[[118.4, -20], [117, -14], [116, -9.2], [118.8, -4], [119.5, 1.5], [122.5, 5], [126.5, 6.5], [130, 14], [136, 25], [141, 34.8], [141, 35.9]],
         motore=("WinGD", "6X72-B", 6, 720, 3086, 15_900, 76, "elettronico", "ABB A175-L", 2, [1, 5, 3, 4, 2, 6]), curva=(164.0, 178, 153, 4.05, 18_700),
         guasti=[("sensore_potenza", 1.15, 1, None)], seme=89),
]


def _coeff(seme: int) -> dict:
    """Com'è fatto davvero il motore: vicino al gemello, mai uguale."""
    from app.tecnica.gemello import COEFFICIENTI

    rng = np.random.default_rng(seme)
    return {k: float(v * rng.uniform(0.8, 1.22)) for k, v in COEFFICIENTI.items()}


def _posizione(rotta: list, t: float) -> tuple[float, float]:
    from math import hypot

    lung = [hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(rotta, rotta[1:])]
    s = t * sum(lung)
    for (a, b), d in zip(zip(rotta, rotta[1:]), lung):
        if s <= d:
            return a[0] + (b[0] - a[0]) * s / d, a[1] + (b[1] - a[1]) * s / d
        s -= d
    return tuple(rotta[-1])


NOMI = {d["nome"].casefold() for d in _NAVI}


def imposta_predefinite(db: Session) -> None:
    for k, v in costi.PREDEFINITI.items():
        if db.get(models.Impostazione, k) is None:
            db.add(models.Impostazione(chiave=k, valore={"v": v}, aggiornata_il=tempo.ora_utc()))
    db.flush()


def carica(db: Session) -> None:
    """Crea la flotta solo se il database non ha navi."""
    from app.servizi import analisi

    imposta_predefinite(db)
    if db.query(models.Nave).count():
        db.commit()
        return
    ora = tempo.ora_utc()
    for d in _NAVI:
        nave = models.Nave(
            id=d["nome"].lower(), nome=d["nome"], tipo=d["tipo"], anno=d["anno"], portata_dwt=d["dwt"], rotta_nome=d["rotta_nome"], rotta=d["rotta"], avanzamento=d["av"],
            velocita_nodi=d["vel"], carburante=d["carb"], giorni_mare_anno=d["giorni"], quota_ue=d["ue"], direttore=d["direttore"], dimostrativa=True, creata_il=ora,
        )
        co, mo, cil, al, corsa, mcr, giri, contr, turbo, nturbo, ordine = d["motore"]
        sfoc75, pmax, pcomp, pscav, gturbo = d["curva"]
        camme = contr == "camme"
        m = models.Motore(
            id=f"mot_{nave.id}", nave_id=nave.id, costruttore=co, modello=mo, cilindri=cil, alesaggio_mm=al, corsa_mm=corsa, mcr_kw=mcr, mcr_giri=giri, controllo=contr,
            turbo_modello=turbo, turbo_numero=nturbo, ordine_scoppio=ordine, prova_banco=banco(mcr, giri, sfoc75, pmax, pcomp, pscav, gturbo, camme),
            limiti=limiti(pmax, gturbo, salita=35 if camme else 40, nox75=15.2 if camme else 13.4), regolazioni={}, simulazione={"seme": d["seme"], "coeff": _coeff(d["seme"]), "guasti": []},
        )
        nave.motore = m
        db.add(nave)
        db.flush()
        _storia(db, nave, m, d, ora, analisi)
    db.commit()


def _guasti_al(d: dict, mesi_fa: float) -> list[dict]:
    """Come sono cresciuti i guasti: da quando sono nati fino a oggi."""
    fuori = []
    for codice, intensita, nato, cil in d["guasti"]:
        eta = nato - mesi_fa
        if eta <= 0:
            continue
        quota = 1.0 if nato <= 1 else float(np.clip(eta / nato, 0, 1)) ** 0.8
        fuori.append({"codice": codice, "intensita": round(intensita * quota, 3), "cilindro": cil})
    if d.get("risolto"):
        codice, intensita, nato, finito = d["risolto"]
        if finito < mesi_fa < nato:
            fuori.append({"codice": codice, "intensita": round(intensita * (nato - mesi_fa) / (nato - finito), 3), "cilindro": None})
    return fuori


def _storia(db: Session, nave: models.Nave, m: models.Motore, d: dict, ora, analisi) -> None:
    rng = np.random.default_rng(d["seme"])
    mesi = [11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0.1]
    risolta = None
    for i, fa in enumerate(mesi):
        quando = ora - timedelta(days=fa * 30.4 + (0 if fa < 1 else float(rng.uniform(-3, 3))), hours=float(rng.uniform(0, 8)))
        carico = d["carico"] if i == len(mesi) - 1 else float(np.clip(d["carico"] + rng.normal(0, 0.035), 0.45, 0.88))
        m.simulazione = {**m.simulazione, "guasti": _guasti_al(d, fa)}
        lat = _posizione(d["rotta"], (d["av"] + i * 0.37) % 1)[1]
        amb = simulatore.ambiente(quando.timetuple().tm_yday, lat, d["seme"] * 100 + i) | {"pci": float(costi.PCI[d["carb"]] + round(rng.normal(0, 60)))}
        v, cil = simulatore.misura(m, carico, {}, amb, d["seme"] * 1000 + i)
        mis = models.Misura(id=f"mis_{nave.id}_{i:02d}", nave_id=nave.id, presa_il=quando, origine="demo", carico=round(carico, 3), valori=v, cilindri=cil, regolazioni={}, creata_il=quando)
        db.add(mis)
        db.flush()
        if d.get("risolto") and fa == d["risolto"][3] and risolta is None:  # l'intervento fatto fra le due misure
            risolta = db.query(models.Diagnosi).filter_by(nave_id=nave.id, stato="aperta").first()
            if risolta is not None:
                db.add(models.Intervento(
                    id=f"int_{nave.id}_01", nave_id=nave.id, diagnosi_id=risolta.id, titolo="Lavaggio della caldaia dei gas di scarico", descrizione="Fatto in porto a Valencia.",
                    priorita="alta", dove="in porto", stato="fatto", creato_il=quando - timedelta(days=30), completato_il=quando - timedelta(days=8),
                ))
                db.flush()
        analisi.registra(db, nave, mis, quando=quando)
    _giornalieri(db, nave, m, d, ora, rng)


def _giornalieri(db: Session, nave: models.Nave, m: models.Motore, d: dict, ora, rng) -> None:
    """Un rapporto per ogni giorno di mare: strada, consumo, spreco, scorrimento della carena."""
    from app.tecnica.curve import CurvaBanco

    curva = CurvaBanco(m.prova_banco)
    misure = db.query(models.Misura).filter_by(nave_id=nave.id).order_by(models.Misura.presa_il).all()
    tempi = np.array([x.presa_il.timestamp() for x in misure])
    spreco = np.array([x.analisi.get("spreco_g", 0.0) for x in misure])
    fine = d.get("scorr", 2.5)
    oggi = tempo.oggi()
    for n in range(330, 0, -1):
        if (n + d["seme"]) % 17 in (0, 1, 2, 3):  # in porto
            continue
        giorno = oggi - timedelta(days=n)
        vento = int(np.clip(rng.gamma(4, 0.95), 1, 9))
        carico = float(np.clip(d["carico"] + rng.normal(0, 0.03), 0.4, 0.9))
        t = (ora - timedelta(days=n)).timestamp()
        g = float(np.interp(t, tempi, spreco))
        scorr = float(max(0.3, 1.2 + (fine - 1.2) * ((330 - n) / 330) ** 1.3 + rng.normal(0, 0.55)))
        vel = d["vel"] * (carico / d["carico"]) ** (1 / 3) * (1 - scorr / 100) * (1 - 0.012 * max(vento - 4, 0))
        pot = m.mcr_kw * carico
        db.add(models.RapportoGiornaliero(
            nave_id=nave.id, giorno=giorno, ore_mare=24, miglia=round(vel * 24, 1), velocita=round(vel, 2), carico=round(carico, 3),
            consumo_t=round(costi.tonnellate_giorno(costi.g_kwh_reali((curva.a("sfoc", carico) or 170) + g, nave.carburante), pot) + rng.normal(0, 0.15), 2),
            spreco_t=round(costi.tonnellate_giorno(costi.g_kwh_reali(g, nave.carburante), pot), 3), vento_beaufort=vento, scorrimento_pct=round(scorr, 2),
        ))
    # Carena: la vede solo la velocità, non il motore
    if fine > 6:
        from app.servizi import analisi

        analisi.controlla_carena(db, nave, tempo.ora_utc())
    db.flush()
