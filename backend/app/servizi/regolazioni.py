"""Le regolazioni del motore: trovare le migliori, provarne una sulla carta, applicarle, verificare che il risparmio sia arrivato."""

from __future__ import annotations

import numpy as np
from sqlalchemy.orm import Session

from app import models, tempo
from app.errors import errore_http
from app.servizi import analisi
from app.servizi.viste import diagnosi_aperte, nome_guasto, ultima_misura
from app.tecnica import simulatore
from app.tecnica.curve import CurvaBanco
from app.tecnica.gemello import NOMI_VINCOLI, Problema, effetti
from app.tecnica.ottimizza import Prova, Ricerca, ottimizza

RUMORE, SCALA = 0.2, 0.8


def problema(m: models.Motore, mis: models.Misura, carico: float | None = None) -> Problema:
    """Lo stato di adesso, riportato a regolazioni zero e al carico chiesto (gli scostamenti restano quelli misurati)."""
    carico = carico or mis.carico
    curva = CurvaBanco(m.prova_banco)
    base = curva.tutto(carico)
    sc = mis.analisi["scostamenti"]
    stato = dict(base)
    for k in ("sfoc", "pmax", "pcomp", "pscav", "t_prima_turbina"):
        stato[k] = base[k] + sc.get(k, 0.0)
    p = Problema(costruttore=m.costruttore, controllo=m.controllo, curva=curva, limiti=m.limiti, carico=carico, stato=stato)
    if mis.regolazioni:
        e = effetti(p.vettore(mis.regolazioni)[None], p.insieme, carico, base["pscav"], deriva=p.deriva)
        for k in ("sfoc", "pmax", "pcomp", "pscav", "t_prima_turbina"):
            stato[k] -= float(e[k][0])
        p = Problema(costruttore=m.costruttore, controllo=m.controllo, curva=curva, limiti=m.limiti, carico=carico, stato=stato)
    stato.setdefault("nox", base.get("nox", 13.0))
    return p


def pronta(db: Session, nave: models.Nave) -> models.Misura:
    mis = ultima_misura(db, nave.id)
    if mis is None:
        raise errore_http(409, "senza_misure", f"Per la {nave.nome} non c'è ancora nessuna misura: senza, non posso calcolare le regolazioni.")
    if not mis.analisi.get("affidabile"):
        raise errore_http(409, "misura_dubbia", f"L'ultima misura della {nave.nome} non è affidabile: prima va controllato lo strumento, altrimenti ottimizzerei un numero sbagliato.")
    if any(mis.analisi.get("scostamenti", {}).get(k) is None for k in ("sfoc", "pmax", "pcomp", "pscav", "t_prima_turbina")):
        raise errore_http(409, "misura_incompleta", f"Nell'ultima misura della {nave.nome} mancano dei valori che servono per non superare i limiti del motore (pressioni o temperatura prima della turbina).")
    return mis


def avvertenze(db: Session, nave: models.Nave) -> list[str]:
    guasti = [d for d in diagnosi_aperte(db, nave.id) if d.guasto not in ("anticipo_basso", "cilindro_sbilanciato", "carena_sporca")]
    fuori = [f"C'è anche un problema da riparare: {nome_guasto(guasti[0]).lower()}. La regolazione non lo risolve."] if guasti else []
    if not nave.motore.limiti.get("nox"):
        fuori.append("Il limite NOx del fascicolo tecnico non è inserito: controllalo prima di cambiare le regolazioni.")
    return fuori


def _carta(r: Ricerca, consigliato: np.ndarray, partenza: np.ndarray) -> dict:
    """La griglia della «carta del motore»: consumo previsto e sicurezza sulle due regolazioni che contano di più."""
    n = 45
    if r.d == 1:
        x = np.linspace(r.lo[0], r.lo[0] + r.ampiezza[0], 61)[:, None]
        m, s = r.gp.prevedi(r.unitari(x))
        p = r.sicurezza(r.unitari(x))
        return {"assi": [r.variabili[0].chiave], "x": x[:, 0].round(2).tolist(), "sfoc": m.round(2).tolist(), "incertezza": s.round(2).tolist(), "sicurezza": p.round(3).tolist()}
    salto = [abs(r.gp.prevedi(r.unitari(np.where(np.arange(r.d) == j, r.lo + r.ampiezza, consigliato)))[0][0] - r.gp.prevedi(r.unitari(np.where(np.arange(r.d) == j, r.lo, consigliato)))[0][0]) for j in range(r.d)]
    a, b = 0, max(range(1, r.d), key=lambda j: salto[j] + (10 if consigliato[j] != partenza[j] else 0))
    xs, ys = (np.linspace(r.lo[j], r.lo[j] + r.ampiezza[j], n) for j in (a, b))
    gx, gy = np.meshgrid(xs, ys)
    pt = np.tile(consigliato, (n * n, 1))
    pt[:, a], pt[:, b] = gx.ravel(), gy.ravel()
    m, _ = r.gp.prevedi(r.unitari(pt))
    p = r.sicurezza(r.unitari(pt))
    return {"assi": [r.variabili[a].chiave, r.variabili[b].chiave], "x": xs.round(3).tolist(), "y": ys.round(3).tolist(), "sfoc": m.reshape(n, n).round(2).tolist(), "sicurezza": p.reshape(n, n).round(3).tolist()}


def calcola(db: Session, nave: models.Nave, carico: float | None = None) -> models.Ottimizzazione:
    """Nave dimostrativa: le prove si fanno sul motore simulato. Nave vera: si impara dalle misure già fatte e si propone la prossima prova."""
    mis, m = pronta(db, nave), nave.motore
    p = problema(m, mis, carico)
    partenza = p.vettore(m.regolazioni or {})
    seme = int((m.simulazione or {}).get("seme", 1)) * 31 + db.query(models.Ottimizzazione).filter_by(nave_id=nave.id).count()
    if nave.dimostrativa:
        r = ottimizza(p.variabili, p.vincoli, p.fisica, simulatore.valuta(m, p, seme), partenza, rumore=RUMORE, scala=SCALA, seme=seme)
        ricerca, prove, consigliato, g, inc, sicuro = r.ricerca, r.prove, r.consigliato, r.risparmio, r.incertezza, r.sicurezza
        modo = "prove"
    else:
        ricerca = Ricerca(p.variabili, p.vincoli, p.fisica, rumore=0.6, scala=1.2, seme=seme)
        for x in db.query(models.Misura).filter_by(nave_id=nave.id).order_by(models.Misura.presa_il).all():
            if abs(x.carico - p.carico) < 0.08 and x.analisi.get("affidabile") and all(x.analisi["scostamenti"].get(k) is not None for k in ("sfoc", "pmax", "pcomp", "t_prima_turbina")):
                v = p.vettore(x.regolazioni or {})
                _, c = p.fisica(v[None])
                ricerca.prove.append(Prova(v, (p.curva.a("sfoc", p.carico) or 0) + x.analisi["scostamenti"]["sfoc"], {k: float(q[0]) for k, q in c.items()}, "misura"))
        ricerca.impara(ottimizza=False)
        scelta = ricerca.prossima(1)
        consigliato = scelta[0] if scelta and scelta[1] > 0.05 else partenza
        prove, modo = ricerca.prove, "piano"
        d, inc = ricerca.gp.differenza(ricerca.unitari(partenza), ricerca.unitari(consigliato))
        g, sicuro = -d, float(ricerca.sicurezza(ricerca.unitari(consigliato))[0])
    u = ricerca.unitari(consigliato)
    vincoli = []
    for v in p.vincoli:
        prima, dopo = (float(ricerca.gp_vincoli[v.chiave].prevedi(z)[0][0]) for z in (ricerca.unitari(partenza), u))
        vincoli.append({"chiave": v.chiave, "nome": NOMI_VINCOLI[v.chiave][0], "unita": NOMI_VINCOLI[v.chiave][1], "limite": v.limite, "prima": round(prima, 1), "dopo": round(dopo, 1)})
    o = models.Ottimizzazione(
        id=analisi.nuovo_id("ott"), nave_id=nave.id, misura_id=mis.id, carico=round(p.carico, 3), partenza=p.dizionario(partenza), consigliata=p.dizionario(consigliato),
        prove=[{"x": p.dizionario(q.x), "sfoc": round(q.obiettivo, 2), "ok": q.ammissibile(p.vincoli), "tipo": q.tipo, "atteso": round(q.atteso, 2) if q.atteso is not None else None} for q in prove],
        vincoli=vincoli, carta={**_carta(ricerca, np.asarray(consigliato), partenza), "modo": modo, "sicurezza_consiglio": round(sicuro, 3), "avvertenze": avvertenze(db, nave)},
        risparmio_g_kwh=round(max(g, 0.0), 2), incertezza_g_kwh=round(inc, 2), creata_il=tempo.ora_utc(),
    )
    db.add(o)
    db.flush()
    return o


def simula(db: Session, nave: models.Nave, scelta: dict, carico: float | None = None) -> dict:
    """«E se alzo la pressione massima di 4 bar?»: risponde il gemello, senza toccare niente."""
    mis = pronta(db, nave)
    p = problema(nave.motore, mis, carico)
    note = {v.chiave: v for v in p.insieme}
    if ignote := set(scelta) - set(note):
        raise errore_http(422, "leva_ignota", f"Il motore della {nave.nome} non ha questa regolazione: {', '.join(ignote)}. Si possono cambiare: " + ", ".join(v.nome.lower() for v in p.insieme) + ".")
    for k, v in scelta.items():
        if not note[k].minimo <= v <= note[k].massimo:
            raise errore_http(422, "fuori_intervallo", f"{note[k].nome}: si può andare solo da {note[k].minimo:g} a {note[k].massimo:g} {note[k].unita}".strip().replace(".", ",") + ".")
    ora = p.vettore(nave.motore.regolazioni or {})
    nuovo = p.vettore({**(nave.motore.regolazioni or {}), **scelta})
    (y0, y1), c = (lambda r: (r[0], r[1]))(p.fisica(np.array([ora, nuovo])))
    vincoli = [{"chiave": v.chiave, "nome": NOMI_VINCOLI[v.chiave][0], "unita": NOMI_VINCOLI[v.chiave][1], "limite": v.limite, "prima": round(float(c[v.chiave][0]), 1), "dopo": round(float(c[v.chiave][1]), 1), "ok": bool(c[v.chiave][1] <= v.limite)} for v in p.vincoli]
    return {"nave_id": nave.id, "nave": nave.nome, "carico": p.carico, "da": p.dizionario(ora), "a": p.dizionario(nuovo), "differenza_g_kwh": round(float(y1 - y0), 2), "vincoli": vincoli, "dentro_i_limiti": all(v["ok"] for v in vincoli), "incertezza_g_kwh": 0.8}


def scheda_direttore(o: dict) -> list[str]:
    """I passi per chi lavora a bordo."""
    passi = ["Mare calmo e carico stabile al " + f"{o['carico'] * 100:.0f}% da almeno un'ora. Fare una misura completa prima di cominciare."]
    for v in o["regolazioni"]:
        if v["da"] == v["a"]:
            continue
        limite = {"pmax": 3, "vit": 3, "compressione": 0.5, "scarico": 0.5, "iniezione": 0.5, "chiusura": 1}.get(v["chiave"], 1)
        n = max(1, int(np.ceil(abs(v["a"] - v["da"]) / limite - 1e-9)))
        tappe = [v["da"] + (v["a"] - v["da"]) * i / n for i in range(1, n + 1)]
        testo = " → ".join(f"{t:+.1f}".replace(".", ",") for t in tappe)
        passi.append(f"{v['nome']}: {testo} {v['unita']}".rstrip() + f" ({v['dove']})." + (" Aspettare 20 minuti e controllare i limiti a ogni passo." if n > 1 else ""))
    passi += ["Fermarsi e tornare al valore di prima se un limite viene superato o un cilindro si scosta di oltre 3 bar.", "Ripetere la misura completa allo stesso carico e ricontrollare la pressione massima ad alto carico.",
              "Verificare che i nuovi valori siano dentro il fascicolo tecnico NOx e annotarli nel registro dei parametri del motore."]
    return passi


def applica(db: Session, o: models.Ottimizzazione) -> tuple[models.Ottimizzazione, models.Misura | None]:
    """Segna la regolazione come fatta a bordo. Navi non comanda il motore: per le navi dimostrative simula anche la misura di controllo."""
    nave = db.get(models.Nave, o.nave_id)
    nave.motore.regolazioni = {k: v for k, v in o.consigliata.items() if v}
    o.stato, o.applicata_il = "applicata", tempo.ora_utc()
    db.flush()
    return o, analisi.simula_misura(db, nave, motivo="Misura di controllo dopo la regolazione (simulata)") if nave.dimostrativa else None
