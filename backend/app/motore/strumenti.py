"""Il catalogo degli strumenti (come `toof_strumenti`): l'unica strada con cui la chat legge e cambia qualcosa.

Ogni strumento gira in un savepoint: se fallisce non lascia tracce a metà. Le scritture lasciano sempre una riga nel registro.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from collections.abc import Callable

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import models, tempo
from app.cervello.testo import contiene, normalizza, parole, somiglia
from app.dati.glossario import VOCI
from app.dati.guasti import SCHEDE
from app.errors import messaggio_http
from app.motore import azioni, registro, ricordi, stato as stato_svc, traccia, turno
from app.motore.contesto import ContestoValido
from app.motore.registro import mancano, rifiuto
from app.servizi import regolazioni, viste

logger = logging.getLogger(__name__)


@dataclass
class ContestoAgente:
    db: Session
    user_id: str
    chat_id: str
    messaggio: str
    history: list[dict]
    stato: dict
    contesto: ContestoValido | None = None
    allegati: list[dict] = field(default_factory=list)
    azioni: list[dict] = field(default_factory=list)
    conferme: list[str] = field(default_factory=list)
    schede: list[dict] = field(default_factory=list)
    fonti: list[dict] = field(default_factory=list)

    def mostra(self, tipo: str, dati: Any, a: dict) -> None:
        if a.get("mostra"):
            self.schede.append({"tipo": tipo, "dati": dati})

    def fonte(self, etichetta: str, href: str) -> None:
        if not any(f["etichetta"] == etichetta for f in self.fonti):
            self.fonti.append({"etichetta": etichetta, "href": href})


@dataclass(frozen=True)
class Strumento:
    nome: str
    descrizione: str
    parametri: dict
    esegui: Callable[[ContestoAgente, dict], dict]
    scrittura: bool = False
    # Le richieste identiche in 24 ore si riconoscono come doppioni
    senza_doppioni: bool = False


CATALOGO: dict[str, Strumento] = {}
NAVE = {"type": "string", "description": "Nome o id della nave. Se manca vale la nave di cui si sta parlando."}
MOSTRA = {"type": "boolean", "description": "Vero se conviene mostrare alla persona anche la scheda grafica."}
SCRITTURE: set[str] = set()


def _p(obbligatori: tuple[str, ...] = (), **proprieta) -> dict:
    return {"type": "object", "properties": proprieta, "required": list(obbligatori), "additionalProperties": False}


def strumento(nome: str, descrizione: str, parametri: dict | None = None, *, scrittura: bool = False, senza_doppioni: bool = False):
    def registra(f):
        CATALOGO[nome] = Strumento(nome, descrizione, parametri or _p(), f, scrittura, senza_doppioni)
        if scrittura:
            SCRITTURE.add(nome)
        return f

    return registra


def definizioni() -> list[dict]:
    from app.motore import scritture  # noqa: F401 - registra gli strumenti di scrittura

    return [{"name": s.nome, "description": s.descrizione, "parameters": s.parametri} for s in CATALOGO.values()]


# ----------------------------------------------------------------------------------------------------------- trovare le cose


def navi_nominate(db: Session, testo: str) -> list[dict]:
    """Le navi scritte nel messaggio, anche con una lettera sbagliata."""
    t, ps, trovate = normalizza(testo), parole(testo), []
    for n in db.query(models.Nave).order_by(models.Nave.nome).all():
        nn = normalizza(n.nome)
        if contiene(t, nn):
            trovate.append((f" {t} ".find(f" {nn} "), n))
        elif " " not in nn:
            simile = next((i for i, p in enumerate(ps) if len(p) >= 5 and somiglia(p, nn)), None)
            if simile is not None:
                trovate.append((t.find(ps[simile]), n))
    return [{"id": n.id, "nome": n.nome} for _, n in sorted(trovate, key=lambda x: x[0])]


class Rifiutato(Exception):
    def __init__(self, risultato: dict) -> None:
        self.risultato = risultato


def nave_di(c: ContestoAgente, a: dict, campo: str = "nave") -> models.Nave:
    """La nave dell'argomento, oppure quella di cui si parla. Se non si capisce si chiede: mai agire sulla nave sbagliata."""
    detto = (a.get(campo) or "").strip()
    nave = None
    if detto:
        nave = c.db.get(models.Nave, detto)
        if nave is None:
            trovate = navi_nominate(c.db, detto)
            if len(trovate) == 1:
                nave = c.db.get(models.Nave, trovate[0]["id"])
        if nave is None:
            nomi = [n.nome for n in c.db.query(models.Nave).order_by(models.Nave.nome).all()]
            raise Rifiutato(rifiuto("non_trovato", f"Non trovo una nave che si chiama «{detto}».", navi=nomi))
    elif c.stato.get("nave"):
        nave = c.db.get(models.Nave, c.stato["nave"]["id"])
    if nave is None:
        tutte = c.db.query(models.Nave).order_by(models.Nave.nome).all()
        if len(tutte) == 1:
            nave = tutte[0]
        else:
            raise Rifiutato(mancano("nave", domanda="Di quale nave parliamo?", navi=[n.nome for n in tutte]))
    stato_svc.imposta_nave(c.stato, nave.id, nave.nome)
    return nave


def _fonte_misura(c: ContestoAgente, nave: models.Nave, mis: models.Misura | None) -> None:
    if mis is not None:
        c.fonte(f"Misura del {tempo.data_estesa(mis.presa_il)} · {nave.nome}", f"/navi/{nave.id}")


def _senza_rotta(n: dict) -> dict:
    return {k: v for k, v in n.items() if k not in ("rotta", "avanzamento")}


# ----------------------------------------------------------------------------------------------------------------- lettura


@strumento("stato_flotta", "Tutte le navi, dalla più cara alla meno cara per lo spreco: stato, consumo, problemi aperti, spreco in tonnellate e dollari. Da usare per «come va la flotta», «quale nave spreca di più», «quanti problemi ho».", _p(mostra=MOSTRA))
def _flotta(c, a):
    f = viste.flotta(c.db)
    navi = [_senza_rotta(n) for n in f["navi"]]
    c.mostra("classifica", {"navi": navi, "totali": f["totali"]}, a)
    c.fonte("Situazione della flotta", "/flotta")
    return {"totali": f["totali"], "navi": navi}


@strumento("leggi_nave", "La situazione completa di una nave: rotta, motore, consumo contro il motore da nuovo, spreco al giorno, problemi aperti, voto CII stimato, regolazioni in uso.", _p(nave=NAVE, mostra=MOSTRA))
def _nave(c, a):
    nave = nave_di(c, a)
    d = viste.dettaglio(c.db, nave)
    r = _senza_rotta(viste.riassunto(c.db, nave))
    c.mostra("nave", r, a)
    _fonte_misura(c, nave, viste.ultima_misura(c.db, nave.id))
    return {**r, "scheda_motore": d["scheda_motore"], "regolazioni": [{k: v[k] for k in ("chiave", "nome", "attuale", "unita", "minimo", "massimo")} for v in d["leve"]], "avvisi": d["misura"]["avvisi"] if d["misura"] else [], "note": d["note"], "scorrimento_pct": d["scorrimento_pct"], "risparmi": d["risparmi"]}


@strumento("diagnostica", "I problemi trovati, con causa, fiducia, prove, costo e rimedio. Senza nave li dà di tutta la flotta. Da usare per «perché consuma tanto», «che problemi ha», «che cosa faccio».", _p(nave=NAVE, tutta_la_flotta={"type": "boolean"}, mostra=MOSTRA))
def _diagnostica(c, a):
    if a.get("tutta_la_flotta"):
        d = [viste.diagnosi_dict(c.db, x) for x in viste.diagnosi_aperte(c.db)]
        d.sort(key=lambda x: -x["spesa"]["usd_giorno"])
        c.mostra("diagnosi", d, a)
        c.fonte("Problemi aperti", "/diagnosi")
        return {"diagnosi": d}
    nave = nave_di(c, a)
    mis = viste.ultima_misura(c.db, nave.id)
    if mis is None:
        raise Rifiutato(rifiuto("non_disponibile", f"Per la {nave.nome} non c'è ancora nessuna misura da analizzare."))
    d = sorted((viste.diagnosi_dict(c.db, x, nave) for x in viste.diagnosi_aperte(c.db, nave.id)), key=lambda x: -x["spesa"]["usd_giorno"])
    if d:
        c.mostra("diagnosi", d, a)
        for x in d:
            stato_svc.aggiungi_entita(c.stato, "diagnosi", x["id"], x["nome"])
    _fonte_misura(c, nave, mis)
    r = viste.riassunto(c.db, nave)
    return {"nave_id": nave.id, "nave": nave.nome, "diagnosi": d, "consumo": r["sfoc"], "atteso": r["sfoc_atteso"], "spreco_g": r["spreco_g"], "spreco": r["spreco"], "spiegato_g": mis.analisi.get("spiegato_g"),
            "affidabile": mis.analisi.get("affidabile"), "avvisi": mis.analisi.get("avvisi", []), "direttore": nave.direttore,
            "fuori_norma": [{k: g[k] for k in ("nome", "scarto", "unita_scarto", "stato")} for g in viste.grandezze(mis) if g["stato"] != "ok"]}


@strumento("leggi_misure", "L'ultima misura completa: ogni grandezza letta, il valore atteso dal motore nuovo e lo scostamento.", _p(nave=NAVE, grandezza={"type": "string", "enum": list(viste.GRANDEZZE)}, mostra=MOSTRA))
def _misure(c, a):
    nave = nave_di(c, a)
    mis = viste.ultima_misura(c.db, nave.id)
    if mis is None:
        raise Rifiutato(rifiuto("non_disponibile", f"Per la {nave.nome} non c'è ancora nessuna misura."))
    g = viste.grandezze(mis)
    if a.get("grandezza"):
        g = [x for x in g if x["chiave"] == a["grandezza"]]
    _fonte_misura(c, nave, mis)
    c.mostra("misura", {"nave": nave.nome, "nave_id": nave.id, "misura": viste.misura_dict(mis), "grandezze": g}, a)
    return {"nave_id": nave.id, "nave": nave.nome, "misura": viste.misura_dict(mis), "grandezze": g}


@strumento("leggi_cilindri", "Pressioni e temperature di ogni cilindro e quanto si scosta ognuno dalla media.", _p(nave=NAVE, cilindro={"type": "integer"}, mostra=MOSTRA))
def _cilindri(c, a):
    nave = nave_di(c, a)
    mis = viste.ultima_misura(c.db, nave.id)
    cil = viste.cilindri(mis) if mis else []
    if not cil:
        raise Rifiutato(rifiuto("non_disponibile", f"Per la {nave.nome} non ho i dati dei singoli cilindri."))
    if a.get("cilindro") and not any(x["n"] == a["cilindro"] for x in cil):
        raise Rifiutato(rifiuto("non_trovato", f"Il motore della {nave.nome} ha {len(cil)} cilindri: il {a['cilindro']} non c'è."))
    problemi = [{"cilindro": d.cilindro, "nome": SCHEDE[d.guasto].nome} for d in viste.diagnosi_aperte(c.db, nave.id) if d.cilindro]
    _fonte_misura(c, nave, mis)
    c.mostra("cilindri", {"nave": nave.nome, "nave_id": nave.id, "cilindri": cil, "scelto": a.get("cilindro"), "problemi": problemi}, a)
    return {"nave_id": nave.id, "nave": nave.nome, "cilindri": cil, "problemi": problemi}


@strumento("andamento", "Come è cambiata nel tempo una grandezza (consumo, pressioni, temperature, spreco in dollari, velocità, carena).", _p(("grandezza",), nave=NAVE, grandezza={"type": "string", "enum": list(viste.ANDAMENTI)}, mesi={"type": "integer", "minimum": 1, "maximum": 36}, mostra=MOSTRA))
def _andamento(c, a):
    nave = nave_di(c, a)
    r = viste.andamento(c.db, nave, a["grandezza"], int(a.get("mesi") or 12))
    if len(r["punti"]) < 2:
        raise Rifiutato(rifiuto("non_disponibile", f"Per la {nave.nome} non ci sono abbastanza dati in quel periodo."))
    c.mostra("grafico", r, a)
    c.fonte(f"Storia della {nave.nome}", f"/navi/{nave.id}")
    v = [p["valore"] for p in r["punti"]]
    n = max(1, len(v) // 4)
    return {**r, "inizio": round(sum(v[:n]) / n, 2), "fine": round(sum(v[-n:]) / n, 2), "minimo": min(v), "massimo": max(v)}


@strumento("curva_motore", "La curva della prova al banco (il motore da nuovo) a ogni carico, con sopra le misure fatte a bordo.", _p(nave=NAVE, grandezza={"type": "string", "enum": list(viste.GRANDEZZE)}, carico={"type": "number", "description": "Frazione della potenza massima, 0-1"}, mostra=MOSTRA))
def _curva(c, a):
    from app.tecnica.curve import CurvaBanco

    nave = nave_di(c, a)
    k = a.get("grandezza") or "sfoc"
    r = viste.curva(c.db, nave, k)
    c.mostra("curva", r, a)
    c.fonte(f"Prova al banco · {nave.nome}", f"/navi/{nave.id}")
    carico = a.get("carico")
    linea = r["linea"]
    return {**r, "linea": linea[::4], "atteso": round(CurvaBanco(nave.motore.prova_banco).a(k, carico), 1) if carico and linea else None, "carico": carico, "migliore": min(linea, key=lambda p: p["valore"]) if linea and k == "sfoc" else None}


@strumento("confronta_navi", "Mette due o più navi una accanto all'altra.", _p(("navi",), navi={"type": "array", "items": {"type": "string"}, "minItems": 2}, mostra=MOSTRA))
def _confronta(c, a):
    prima = c.stato.get("nave")
    trovate = [nave_di(c, {"nave": n}) for n in a["navi"]]
    c.stato["nave"] = prima
    if len({n.id for n in trovate}) < 2:
        raise Rifiutato(mancano("navi", domanda="Con quale altra nave la confronto?", navi=[n.nome for n in c.db.query(models.Nave).all()]))
    r = [_senza_rotta(viste.riassunto(c.db, n)) for n in trovate]
    c.mostra("confronto", r, a)
    c.fonte("Situazione della flotta", "/flotta")
    return {"navi": r}


@strumento("calcola_risparmio", "Quanto si risparmia: spreco attuale, conto dei risparmi già verificati e, se si danno i grammi, quanto valgono in soldi.", _p(nave=NAVE, tutta_la_flotta={"type": "boolean"}, g_kwh={"type": "number"}, percento={"type": "number"}, mostra=MOSTRA))
def _risparmio(c, a):
    from app.tecnica import costi

    if a.get("tutta_la_flotta"):
        t = viste.flotta(c.db)["totali"]
        r = viste.risparmi(c.db)
        c.mostra("risparmio", r, a)
        c.fonte("Risparmi verificati", "/flotta")
        consumo_anno = sum(n["consumo_t_giorno"] * c.db.get(models.Nave, n["id"]).giorni_mare_anno * n["costo_tonnellata"] for n in viste.flotta(c.db)["navi"])
        return {"flotta": True, "spreco": t["spreco"], "risparmi": r, "spesa_carburante_anno": round(consumo_anno), "un_percento_anno": round(consumo_anno / 100)}
    nave = nave_di(c, a)
    s, imp = viste.riassunto(c.db, nave), viste.impostazioni(c.db)
    out = {"nave_id": nave.id, "nave": nave.nome, "spreco": s["spreco"], "spreco_motore": s["spreco_motore"], "spreco_carena": s["spreco_carena"], "costo_tonnellata": s["costo_tonnellata"], "consumo_t_giorno": s["consumo_t_giorno"], "risparmi": viste.risparmi(c.db, nave.id, imp)}
    g = a.get("g_kwh") or ((s["sfoc"] or 0) * a["percento"] / 100 if a.get("percento") else None)
    if g:
        out["ipotesi"] = {"g_kwh": round(g, 2), **{k: round(v, 2 if k == "t_giorno" else 0) for k, v in costi.spesa(g, nave.motore.mcr_kw * (s["carico"] or 0.7), nave.carburante, nave.quota_ue, nave.giorni_mare_anno, imp).items()}}
    c.mostra("risparmio", out["risparmi"], {"mostra": a.get("mostra") and out["risparmi"]["voci"]})
    c.fonte(f"Conto della {nave.nome}", f"/navi/{nave.id}")
    return out


@strumento("simula_regolazione", "«E se…?»: che cosa succede al consumo e ai limiti cambiando una regolazione, senza toccare niente. I valori sono scarti dalla regolazione di fabbrica. Le regolazioni di ogni motore si leggono con leggi_nave.",
           _p(("regolazioni",), nave=NAVE, regolazioni={"type": "object", "additionalProperties": {"type": "number"}}, carico={"type": "number"}, mostra=MOSTRA))
def _simula(c, a):
    nave = nave_di(c, a)
    r = regolazioni.simula(c.db, nave, {k: float(v) for k, v in a["regolazioni"].items()}, a.get("carico"))
    r["leve"] = [{k: v[k] for k in ("chiave", "nome", "unita")} for v in viste.leve_dict(nave.motore)]
    r["risparmio"] = _risparmio(c, {"nave": nave.id, "g_kwh": abs(r["differenza_g_kwh"]) or 0.001})["ipotesi"]
    c.mostra("simulazione", r, a)
    return r


@strumento("leggi_interventi", "I lavori programmati o fatti, con scadenza e stato.", _p(nave=NAVE, tutta_la_flotta={"type": "boolean"}, solo_aperti={"type": "boolean"}, mostra=MOSTRA))
def _interventi(c, a):
    nave = None if a.get("tutta_la_flotta") or not (a.get("nave") or c.stato.get("nave")) else nave_di(c, a)
    r = viste.interventi(c.db, nave.id if nave else None, aperti=a.get("solo_aperti", True))
    if r:
        c.mostra("interventi", r, a)
    for i in r[:6]:
        stato_svc.aggiungi_entita(c.stato, "intervento", i["id"], i["titolo"])
    c.fonte("Interventi", "/interventi")
    return {"nave": nave.nome if nave else None, "interventi": r}


@strumento("leggi_ottimizzazioni", "Le ricerche di regolazioni già fatte, con il consiglio e se il risparmio è stato verificato.", _p(nave=NAVE, mostra=MOSTRA))
def _ottimizzazioni(c, a):
    nave = nave_di(c, a) if a.get("nave") or c.stato.get("nave") else None
    r = viste.ottimizzazioni(c.db, nave.id if nave else None, 10)
    if r:
        c.mostra("regolazione", r[0], a)
    c.fonte("Ottimizzazioni", "/ottimizza")
    return {"nave": nave.nome if nave else None, "ottimizzazioni": [{k: v for k, v in o.items() if k not in ("carta", "prove")} for o in r]}


@strumento("leggi_impostazioni", "Prezzi dei carburanti, costo della CO₂ e cambio usati nei conti.", _p(mostra=MOSTRA))
def _impostazioni(c, a):
    from app.servizi.scritture import NOMI_IMPOSTAZIONI

    imp = viste.impostazioni(c.db)
    c.fonte("Impostazioni", "/impostazioni")
    r = {"voci": [{"chiave": k, "nome": n, "unita": u, "valore": imp[k]} for k, (n, u, _, _) in NOMI_IMPOSTAZIONI.items()], "data_prezzi": imp["data_prezzi"]}
    c.mostra("prezzi", r, a)
    return r


@strumento("cerca_conoscenza", "Spiega una parola o un'idea delle navi a chi non la conosce (SFOC, turbosoffiante, NOx, CII…), oppure la scheda di un guasto.", _p(("domanda",), domanda={"type": "string"}, mostra=MOSTRA))
def _conoscenza(c, a):
    voci = trova_voci(a["domanda"])
    if not voci:
        return {"voci": []}
    c.mostra("termine", voci[0], a)
    return {"voci": voci[:3]}


def trova_voci(domanda: str) -> list[dict]:
    from app.cervello.testo import radici

    t, rad = normalizza(domanda), set(radici(domanda))
    punti = []
    tutte = VOCI + [{"id": s.codice, "titolo": s.nome, "chiavi": [s.nome.lower()], "testo": f"{s.semplice} {s.perche_consuma} Come si controlla: {s.controllo} Rimedio: {s.rimedio}"} for s in SCHEDE.values()]
    for v in tutte:
        esatte = max((len(normalizza(k)) for k in v["chiavi"] if contiene(t, normalizza(k))), default=0)
        comuni = max((len(rad & r) / len(r) for k in v["chiavi"] if (r := set(radici(k)))), default=0)
        p = 10 + esatte if esatte else (comuni * 5 if comuni >= 0.6 else 0)
        if p:
            punti.append((p, v))
    return [{k: v[k] for k in ("id", "titolo", "testo")} for _, v in sorted(punti, key=lambda x: -x[0])]


@strumento("leggi_ricordi", "Le cose che la persona ha chiesto di ricordare.")
def _ricordi(c, a):
    return {"ricordi": ricordi.per_il_contesto(c.db, c.user_id)}


@strumento("leggi_rapporti", "I rapporti già creati.", _p(mostra=MOSTRA))
def _rapporti(c, a):
    r = c.db.query(models.Rapporto).order_by(models.Rapporto.creato_il.desc()).limit(10).all()
    c.fonte("Rapporti", "/rapporti")
    out = [{"id": x.id, "titolo": x.titolo, "tipo": x.tipo, "creato_il": x.creato_il.isoformat()} for x in r]
    if out:
        c.mostra("rapporti", out, a)
    return {"rapporti": out}


@strumento("storico_azioni", "Che cosa ha fatto Navi di recente in questa chat e che cosa si può ancora annullare.")
def _storico(c, a):
    return {"azioni": azioni.recenti_della_chat(c.db, c.chat_id, c.user_id, 12)}


@strumento("riepilogo_oggi", "Le cose da guardare oggi: problemi gravi, interventi in scadenza, proposte in attesa, misure vecchie.", _p(mostra=MOSTRA))
def _oggi(c, a):
    r = oggi(c.db, c.user_id)
    c.mostra("oggi", r, a)
    c.fonte("Situazione della flotta", "/flotta")
    return r


def oggi(db: Session, user_id: str) -> dict:
    """Anche per la colonna «Oggi» della chat."""
    f = viste.flotta(db)
    voci = []
    for d in sorted((viste.diagnosi_dict(db, x) for x in viste.diagnosi_aperte(db)), key=lambda x: (x["stato"] == "in_lavorazione", -x["spesa"]["usd_giorno"])):
        if d["famiglia"] == "misura":
            voci.append({"tipo": "dato", "nave_id": d["nave_id"], "nave": d["nave"], "testo": d["nome"], "valore": "dato da controllare", "domanda": f"Che cosa succede alla misura della {d['nave']}?", "peso": 900})
        elif d["stato"] == "aperta":
            voci.append({"tipo": "problema", "nave_id": d["nave_id"], "nave": d["nave"], "testo": d["nome"], "usd_giorno": d["spesa"]["usd_giorno"], "gravita": d["gravita"], "domanda": f"Perché la {d['nave']} consuma troppo?", "peso": d["spesa"]["usd_giorno"]})
    for i in viste.interventi(db, aperti=True):
        if i["scadenza"] and date.fromisoformat(i["scadenza"]) <= tempo.tra_giorni(7):
            quando = date.fromisoformat(i["scadenza"])
            voci.append({"tipo": "scadenza", "nave_id": i["nave_id"], "nave": i["nave"], "testo": i["titolo"], "valore": ("scaduto " if i["scaduto"] else "scade ") + tempo.quanto_fa(quando), "domanda": f"Dimmi degli interventi della {i['nave']}", "peso": 2000 if i["scaduto"] else 1500})
    for z in azioni.tutte_in_attesa(db, user_id):
        voci.append({"tipo": "conferma", "nave_id": z.nave_id, "nave": None, "testo": z.etichetta, "valore": "aspetta il tuo ok", "chat_id": z.chat_id, "peso": 3000})
    for n in f["navi"]:
        if n["ultima_misura"] is None or (tempo.ora_utc() - tempo.datetime.fromisoformat(n["ultima_misura"])).days > 45:
            voci.append({"tipo": "misura", "nave_id": n["id"], "nave": n["nome"], "testo": "Misura vecchia o mancante", "valore": "serve una misura nuova", "domanda": f"Scrivi alla {n['nome']} per chiedere una misura", "peso": 700})
    voci.sort(key=lambda v: -v.pop("peso"))
    return {"voci": voci[:8], "altre": max(0, len(voci) - 8), "totali": f["totali"]}


PAGINE_APRIBILI = {"flotta": "/flotta", "diagnosi": "/diagnosi", "ottimizza": "/ottimizza", "interventi": "/interventi", "dati": "/dati", "rapporti": "/rapporti", "impostazioni": "/impostazioni", "nave": "/navi/"}


@strumento("apri_pagina", "Porta la persona su una pagina di Navi.", _p(("pagina",), pagina={"type": "string", "enum": list(PAGINE_APRIBILI)}, nave=NAVE))
def _apri(c, a):
    href, nome = PAGINE_APRIBILI[a["pagina"]], a["pagina"].capitalize()
    if a["pagina"] == "nave":
        nave = nave_di(c, a)
        href, nome = f"/navi/{nave.id}", nave.nome
    elif a["pagina"] == "ottimizza" and (a.get("nave") or c.stato.get("nave")):
        href += f"?nave={nave_di(c, a).id}"
    c.schede.append({"tipo": "navigazione", "dati": {"href": href, "nome": nome}})
    return {"aperta": nome}


# --------------------------------------------------------------------------------------------------------------- esecuzione

_TIPI = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def _argomenti(s: Strumento, a: Any) -> tuple[dict, str | None]:
    """Controllo di base: un modello vero può sbagliare tipo o inventare campi."""
    if not isinstance(a, dict):
        return {}, "gli argomenti devono essere un oggetto"
    prop = s.parametri["properties"]
    puliti = {k: v for k, v in a.items() if k in prop and v is not None}
    for k, v in list(puliti.items()):
        t = prop[k].get("type")
        if t == "integer" and isinstance(v, float) and v.is_integer():
            puliti[k] = v = int(v)
        if t in _TIPI and (not isinstance(v, _TIPI[t]) or (t in ("integer", "number") and isinstance(v, bool))):
            return {}, f"«{k}» deve essere di tipo {t}"
        if "enum" in prop[k] and v not in prop[k]["enum"]:
            return {}, f"«{k}» deve essere uno di: {', '.join(map(str, prop[k]['enum']))}"
    if mancanti := [k for k in s.parametri["required"] if k not in puliti]:
        return {}, "manca " + ", ".join(mancanti)
    return puliti, None


def esegui(c: ContestoAgente, nome: str, argomenti: Any) -> dict:
    definizioni()
    s = CATALOGO.get(nome)
    inizio = time.monotonic()
    if s is None:
        traccia.registra_strumento(nome[:60], 0, "errore", "sconosciuto")
        return {"errore": f"Lo strumento «{nome}» non esiste."}
    a, difetto = _argomenti(s, argomenti)
    chiave = registro.chiave_operazione(nome, a) if s.scrittura else ""
    segni = (len(c.azioni), len(c.conferme), len(c.schede), len(c.fonti))
    if difetto:
        risultato = rifiuto("non_valido", f"Argomenti non validi: {difetto}.")
    elif s.senza_doppioni and (gia := registro.gia_fatta_di_recente(c.db, c.chat_id, chiave)) is not None:
        risultato = rifiuto("duplicato", f"L'avevo già fatto: {gia.etichetta}.", azione_id=gia.id)
    else:
        try:
            with turno.savepoint(c.db):
                risultato = s.esegui(c, {**a, "_chiave": chiave} if s.scrittura else a)
        except Rifiutato as exc:
            risultato = exc.risultato
        except HTTPException as exc:
            risultato = rifiuto({404: "non_trovato", 409: "non_disponibile"}.get(exc.status_code, "non_valido"), messaggio_http(exc) or "Non si può fare.")
        except Exception:  # noqa: BLE001 - uno strumento rotto non deve far cadere il turno
            logger.exception("Strumento %s", nome)
            risultato = rifiuto("errore", registro.DETTAGLIO_ERRORE)
        if registro.CHIAVE_INTERNA in risultato:  # niente schede o esiti di qualcosa che è stato annullato
            del c.azioni[segni[0]:], c.conferme[segni[1]:], c.schede[segni[2]:], c.fonti[segni[3]:]
    esito = registro.classifica(risultato)
    if s.scrittura and not esito.riuscita:
        registro.scrivi_fallita(c.db, user_id=c.user_id, chat_id=c.chat_id, strumento=nome, esito=esito, chiave=chiave)
    traccia.registra_strumento(nome, int((time.monotonic() - inizio) * 1000), "ok" if esito.riuscita else ("errore" if esito.esito_codice == "errore" else "respinto"), None if esito.riuscita else esito.esito_codice)
    return registro.senza_interni(risultato)
