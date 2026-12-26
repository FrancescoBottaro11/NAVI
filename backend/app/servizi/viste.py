"""Come si mostrano i dati, uguali per le pagine e per la chat: un numero solo per ogni cosa, calcolato in un posto solo."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app import models, tempo
from app.dati.guasti import SCHEDE
from app.servizi import analisi
from app.tecnica import costi
from app.tecnica.curve import CurvaBanco
from app.tecnica.gemello import leve
from app.tecnica.grandezze import AMBIENTE, CANALI, GRANDEZZE

APERTE = analisi.APERTE
NOMI_CARBURANTE = {"VLSFO": "olio a basso zolfo (VLSFO)", "HSFO": "olio ad alto zolfo (HSFO) con lavafumi", "MGO": "gasolio marino (MGO)", "GNL": "gas naturale (GNL)"}


def impostazioni(db: Session) -> dict:
    return {**costi.PREDEFINITI, **{r.chiave: r.valore.get("v") for r in db.query(models.Impostazione).all()}}


def ultima_misura(db: Session, nave_id: str) -> models.Misura | None:
    return db.query(models.Misura).filter_by(nave_id=nave_id).order_by(models.Misura.presa_il.desc()).first()


def diagnosi_aperte(db: Session, nave_id: str | None = None) -> list[models.Diagnosi]:
    q = db.query(models.Diagnosi).filter(models.Diagnosi.stato.in_(APERTE))
    return (q.filter_by(nave_id=nave_id) if nave_id else q).order_by(models.Diagnosi.costo_g_kwh.desc()).all()


def _spesa(nave: models.Nave, g: float, potenza: float, imp: dict) -> dict:
    return costi.spesa(g, potenza, nave.carburante, nave.quota_ue, nave.giorni_mare_anno, imp)


def _spesa_t(nave: models.Nave, t_giorno: float, imp: dict) -> dict:
    usd = t_giorno * costi.costo_tonnellata(nave.carburante, nave.quota_ue, imp)
    g = nave.giorni_mare_anno
    return {"t_giorno": t_giorno, "usd_giorno": usd, "usd_anno": usd * g, "t_anno": t_giorno * g, "co2_t_anno": t_giorno * g * costi.CO2[nave.carburante]}


def _tondo(s: dict) -> dict:
    return {k: round(v, 2 if k == "t_giorno" else 0) for k, v in s.items()}


def nome_guasto(d: models.Diagnosi) -> str:
    return SCHEDE[d.guasto].nome + (f" (cilindro {d.cilindro})" if d.cilindro else "")


def diagnosi_dict(db: Session, d: models.Diagnosi, nave: models.Nave | None = None, imp: dict | None = None) -> dict:
    nave, imp = nave or db.get(models.Nave, d.nave_id), imp or impostazioni(db)
    s = SCHEDE[d.guasto]
    mis = db.get(models.Misura, d.misura_id) if d.misura_id else ultima_misura(db, nave.id)
    carico = mis.carico if mis else 0.7
    if d.guasto == "carena_sporca":
        spesa = _spesa_t(nave, analisi.costo_carena(nave, d.intensita, carico), imp)
    else:
        spesa = _spesa(nave, d.costo_g_kwh, nave.motore.mcr_kw * carico, imp)
    interventi = db.query(models.Intervento).filter_by(diagnosi_id=d.id).all()
    return {
        "id": d.id, "nave_id": nave.id, "nave": nave.nome, "guasto": d.guasto, "nome": nome_guasto(d), "cilindro": d.cilindro, "famiglia": s.famiglia, "fiducia": d.fiducia,
        "gravita": d.gravita, "stato": d.stato, "g_kwh": d.costo_g_kwh, "spesa": _tondo(spesa), "semplice": s.semplice, "perche_consuma": s.perche_consuma, "controllo": s.controllo,
        "rimedio": s.rimedio, "dove": s.dove, "durata": s.durata, "urgenza": s.urgenza, "si_regola": s.si_regola, "prove": d.prove, "nota": d.nota,
        "aperta_il": d.aperta_il.isoformat(), "chiusa_il": d.chiusa_il.isoformat() if d.chiusa_il else None,
        "interventi": [{"id": i.id, "titolo": i.titolo, "stato": i.stato} for i in interventi],
    }


def semaforo(mis: models.Misura | None, aperte: list[models.Diagnosi]) -> str:
    if mis is None:
        return "senza_dati"
    if not mis.analisi.get("affidabile", True):
        return "dato"
    if any(d.gravita == "alta" for d in aperte):
        return "allarme"
    return "attenzione" if aperte else "ok"


def riassunto(db: Session, nave: models.Nave, imp: dict | None = None) -> dict:
    imp = imp or impostazioni(db)
    m, mis = nave.motore, ultima_misura(db, nave.id)
    aperte = diagnosi_aperte(db, nave.id)
    carico = mis.carico if mis else 0.7
    carena = next((d for d in aperte if d.guasto == "carena_sporca"), None)
    spesa_motore = _spesa(nave, (mis.analisi.get("spreco_g") or 0) if mis else 0, m.mcr_kw * carico, imp)
    spesa_carena = _spesa_t(nave, analisi.costo_carena(nave, carena.intensita, carico), imp) if carena else _spesa_t(nave, 0, imp)
    totale = {k: spesa_motore[k] + spesa_carena[k] for k in spesa_motore}
    an = mis.analisi if mis else {}
    consumo_giorno = costi.tonnellate_giorno(costi.g_kwh_reali(an.get("iso", {}).get("sfoc") or 0, nave.carburante), m.mcr_kw * carico)
    anno = tempo.oggi().replace(month=1, day=1)
    righe = db.query(models.RapportoGiornaliero).filter(models.RapportoGiornaliero.nave_id == nave.id, models.RapportoGiornaliero.giorno >= max(anno, tempo.oggi() - timedelta(days=365))).all()
    voto = costi.cii(nave.tipo, nave.portata_dwt or 0, nave.carburante, sum(r.consumo_t for r in righe) * 1.08, sum(r.miglia for r in righe), tempo.oggi().year) if len(righe) > 30 else None
    return {
        "id": nave.id, "nome": nave.nome, "tipo": nave.tipo, "anno": nave.anno, "portata_dwt": nave.portata_dwt, "rotta_nome": nave.rotta_nome, "rotta": nave.rotta, "avanzamento": nave.avanzamento,
        "velocita_nodi": nave.velocita_nodi, "carburante": nave.carburante, "carburante_nome": NOMI_CARBURANTE.get(nave.carburante, nave.carburante), "direttore": nave.direttore, "dimostrativa": nave.dimostrativa,
        "motore": f"{m.costruttore} {m.modello}", "potenza_kw": m.mcr_kw, "semaforo": semaforo(mis, aperte), "carico": carico if mis else None,
        "sfoc": an.get("iso", {}).get("sfoc"), "sfoc_atteso": an.get("atteso", {}).get("sfoc"), "spreco_g": an.get("spreco_g", 0.0) if mis else None, "affidabile": an.get("affidabile", False),
        "spreco": _tondo(totale), "spreco_motore": _tondo(spesa_motore), "spreco_carena": _tondo(spesa_carena), "consumo_t_giorno": round(consumo_giorno, 1),
        "costo_tonnellata": round(costi.costo_tonnellata(nave.carburante, nave.quota_ue, imp)), "ultima_misura": mis.presa_il.isoformat() if mis else None,
        "problemi": [{"id": d.id, "nome": nome_guasto(d), "gravita": d.gravita, "g_kwh": d.costo_g_kwh} for d in aperte], "cii": voto,
    }


def risparmi(db: Session, nave_id: str | None = None, imp: dict | None = None) -> dict:
    """Il conto dei risparmi verificati, dal giorno in cui sono cominciati a oggi."""
    imp = imp or impostazioni(db)
    q = db.query(models.Risparmio)
    righe = (q.filter_by(nave_id=nave_id) if nave_id else q).order_by(models.Risparmio.dal.desc()).all()
    voci = []
    for r in righe:
        nave = db.get(models.Nave, r.nave_id)
        giorni = (tempo.oggi() - r.dal).days * nave.giorni_mare_anno / 365
        usd = r.t_giorno * costi.costo_tonnellata(nave.carburante, nave.quota_ue, imp)
        voci.append({"id": r.id, "nave_id": r.nave_id, "nave": nave.nome, "descrizione": r.descrizione, "origine": r.origine, "g_kwh": r.g_kwh, "t_giorno": r.t_giorno, "usd_giorno": round(usd), "dal": r.dal.isoformat(),
                     "t_finora": round(r.t_giorno * giorni, 1), "usd_finora": round(usd * giorni), "simulato": nave.dimostrativa})
    return {"voci": voci, "usd_giorno": sum(v["usd_giorno"] for v in voci), "usd_finora": sum(v["usd_finora"] for v in voci), "t_finora": round(sum(v["t_finora"] for v in voci), 1)}


def flotta(db: Session) -> dict:
    imp = impostazioni(db)
    navi = [riassunto(db, n, imp) for n in db.query(models.Nave).order_by(models.Nave.nome).all()]
    navi.sort(key=lambda n: -n["spreco"]["usd_giorno"])
    somma = lambda k: round(sum(n["spreco"][k] for n in navi), 2 if k == "t_giorno" else 0)
    r = risparmi(db, imp=imp)
    return {
        "navi": navi, "totali": {"navi": len(navi), "spreco": {k: somma(k) for k in ("t_giorno", "usd_giorno", "usd_anno", "t_anno", "co2_t_anno")}, "consumo_t_giorno": round(sum(n["consumo_t_giorno"] for n in navi), 1),
                                 "problemi": sum(len(n["problemi"]) for n in navi), "risparmio_usd_giorno": r["usd_giorno"], "risparmio_usd_finora": r["usd_finora"]},
        "dimostrativa": any(n["dimostrativa"] for n in navi),
    }


def _stato_grandezza(k: str, scarto: float) -> str:
    z = abs(scarto) / GRANDEZZE[k].sigma
    return "ok" if z < 2 else "attenzione" if z < 4 else "allarme"


def grandezze(mis: models.Misura) -> list[dict]:
    an, fuori = mis.analisi, []
    for k in CANALI:
        g = GRANDEZZE[k]
        if an.get("iso", {}).get(k) is None or an.get("atteso", {}).get(k) is None:
            continue
        s = an["scostamenti"].get(k, 0.0)
        assoluto = {"giri_turbo": "giri/min", "indice": ""}.get(k, g.unita)
        dec = 0 if k == "giri_turbo" else g.decimali
        fuori.append({"chiave": k, "nome": g.nome, "unita": assoluto, "unita_scarto": g.unita, "decimali": dec, "letto": mis.valori.get(k), "iso": round(an["iso"][k], dec), "atteso": round(an["atteso"][k], dec),
                      "scarto": round(s, g.decimali), "decimali_scarto": g.decimali, "stato": _stato_grandezza(k, s), "spiegazione": g.spiegazione})
    return fuori


def cilindri(mis: models.Misura) -> list[dict]:
    import statistics as st

    fuori = []
    for c in mis.cilindri:
        voce = {"n": c["n"]}
        for k, (att, all_) in {"pmax": (3, 5), "pcomp": (3, 5), "t_scarico": (20, 40)}.items():
            if c.get(k) is None:
                continue
            med = st.mean([x[k] for x in mis.cilindri if x.get(k) is not None])
            s = c[k] - med
            voce |= {k: c[k], f"{k}_scarto": round(s, 1), f"{k}_stato": "allarme" if abs(s) >= all_ else "attenzione" if abs(s) >= att else "ok"}
        fuori.append(voce)
    return fuori


def misura_dict(mis: models.Misura) -> dict:
    return {"id": mis.id, "nave_id": mis.nave_id, "presa_il": mis.presa_il.isoformat(), "origine": mis.origine, "nome_file": mis.nome_file, "carico": mis.carico, "potenza_kw": mis.valori.get("potenza_kw"), "sfoc": mis.analisi.get("iso", {}).get("sfoc"),
            "spreco_g": mis.analisi.get("spreco_g"), "affidabile": mis.analisi.get("affidabile"), "avvisi": mis.analisi.get("avvisi", []), "regolazioni": mis.regolazioni,
            "ambiente": [{"nome": n, "valore": mis.valori[k], "unita": u} for k, (n, u) in AMBIENTE.items() if mis.valori.get(k) is not None]}


def leve_dict(m: models.Motore) -> list[dict]:
    return [{"chiave": v.chiave, "nome": v.nome, "unita": v.unita, "minimo": v.minimo, "massimo": v.massimo, "passo": v.passo, "spiegazione": v.spiegazione, "dove": v.dove, "attuale": float((m.regolazioni or {}).get(v.chiave, 0.0))} for v in leve(m.costruttore, m.controllo)]


def dettaglio(db: Session, nave: models.Nave) -> dict:
    imp, m, mis = impostazioni(db), nave.motore, ultima_misura(db, nave.id)
    storiche = db.query(models.Diagnosi).filter(models.Diagnosi.nave_id == nave.id, models.Diagnosi.stato.in_(("risolta", "ignorata"))).order_by(models.Diagnosi.chiusa_il.desc()).limit(8).all()
    return {
        **riassunto(db, nave, imp), "note": nave.note, "quota_ue": nave.quota_ue, "giorni_mare_anno": nave.giorni_mare_anno,
        "scheda_motore": {"costruttore": m.costruttore, "modello": m.modello, "cilindri": m.cilindri, "alesaggio_mm": m.alesaggio_mm, "corsa_mm": m.corsa_mm, "mcr_kw": m.mcr_kw, "mcr_giri": m.mcr_giri, "controllo": m.controllo,
                          "turbo_modello": m.turbo_modello, "turbo_numero": m.turbo_numero, "ordine_scoppio": m.ordine_scoppio, "limiti": m.limiti},
        "leve": leve_dict(m), "misura": misura_dict(mis) if mis else None, "grandezze": grandezze(mis) if mis else [], "cilindri": cilindri(mis) if mis else [],
        "giri": mis.valori.get("giri") if mis else None, "spiegato_g": mis.analisi.get("spiegato_g") if mis else None,
        "diagnosi": [diagnosi_dict(db, d, nave, imp) for d in diagnosi_aperte(db, nave.id)], "diagnosi_chiuse": [diagnosi_dict(db, d, nave, imp) for d in storiche],
        "risparmi": risparmi(db, nave.id, imp), "scorrimento_pct": analisi.scorrimento_recente(db, nave.id),
    }


# --------------------------------------------------------------------------------------------------------------- andamenti

ANDAMENTI = {**{k: (g.nome, g.unita, g.decimali) for k, g in GRANDEZZE.items()}, "costo": ("Spreco", "$/giorno", 0), "scorrimento": ("Velocità persa dalla carena", "%", 1), "velocita": ("Velocità", "nodi", 1), "carico": ("Carico del motore", "%", 0), "consumo_giorno": ("Carburante consumato", "t/giorno", 1)}


def andamento(db: Session, nave: models.Nave, chiave: str, mesi: int = 12) -> dict:
    """Le grandezze del motore come scarto dal motore nuovo, così carichi e climi diversi si possono confrontare."""
    dal = tempo.ora_utc() - timedelta(days=mesi * 30.5)
    nome, unita, dec = ANDAMENTI[chiave]
    out = {"nave_id": nave.id, "nave": nave.nome, "chiave": chiave, "nome": nome, "unita": unita, "decimali": dec, "riferimento": None, "relativo": False}
    if chiave in ("scorrimento", "velocita", "consumo_giorno", "carico"):
        campo = {"scorrimento": "scorrimento_pct", "velocita": "velocita", "consumo_giorno": "consumo_t", "carico": "carico"}[chiave]
        righe = db.query(models.RapportoGiornaliero).filter(models.RapportoGiornaliero.nave_id == nave.id, models.RapportoGiornaliero.giorno >= tempo.locale(dal).date()).order_by(models.RapportoGiornaliero.giorno).all()
        fattore, settimane = 100 if chiave == "carico" else 1, {}
        for r in righe:
            if getattr(r, campo) is not None:
                settimane.setdefault(r.giorno - timedelta(days=r.giorno.weekday()), []).append(getattr(r, campo) * fattore)
        out["punti"] = [{"quando": k.isoformat(), "valore": round(sum(v) / len(v), max(dec, 1))} for k, v in settimane.items()]
        return out
    righe = db.query(models.Misura).filter(models.Misura.nave_id == nave.id, models.Misura.presa_il >= dal).order_by(models.Misura.presa_il).all()
    imp, punti = impostazioni(db), []
    for r in righe:
        if chiave == "costo":
            v = _spesa(nave, r.analisi.get("spreco_g") or 0, nave.motore.mcr_kw * r.carico, imp)["usd_giorno"]
        else:
            v = r.analisi.get("scostamenti", {}).get(chiave)
        if v is not None:
            punti.append({"quando": r.presa_il.date().isoformat(), "valore": round(v, dec), "carico": r.carico, "affidabile": r.analisi.get("affidabile", True)})
    out |= {"punti": punti, "riferimento": 0.0, "relativo": chiave != "costo"}
    return out


def curva(db: Session, nave: models.Nave, chiave: str = "sfoc") -> dict:
    c, g = CurvaBanco(nave.motore.prova_banco), GRANDEZZE[chiave]
    dec = 0 if chiave == "giri_turbo" else g.decimali
    linea = [{"carico": round(x / 100, 2), "valore": round(c.a(chiave, x / 100), dec + 1)} for x in range(int(c.carichi[0] * 100), int(c.carichi[-1] * 100) + 1, 3)] if c.a(chiave, 0.75) is not None else []
    misure = db.query(models.Misura).filter_by(nave_id=nave.id).order_by(models.Misura.presa_il).all()
    return {"nave_id": nave.id, "nave": nave.nome, "chiave": chiave, "nome": g.nome, "unita": "giri/min" if chiave == "giri_turbo" else g.unita, "decimali": dec, "linea": linea,
            "misure": [{"carico": m.carico, "valore": round(m.analisi["iso"][chiave], dec + 1), "quando": m.presa_il.date().isoformat(), "ultima": m is misure[-1]} for m in misure if m.analisi.get("iso", {}).get(chiave) is not None]}


def intervento_dict(db: Session, i: models.Intervento) -> dict:
    nave = db.get(models.Nave, i.nave_id)
    return {"id": i.id, "nave_id": i.nave_id, "nave": nave.nome, "diagnosi_id": i.diagnosi_id, "titolo": i.titolo, "descrizione": i.descrizione, "priorita": i.priorita, "dove": i.dove, "scadenza": i.scadenza.isoformat() if i.scadenza else None,
            "scaduto": bool(i.scadenza and i.scadenza < tempo.oggi() and i.stato != "fatto"), "stato": i.stato, "risparmio_usd_giorno": i.risparmio_usd_giorno, "versione": i.versione, "creato_il": i.creato_il.isoformat(),
            "completato_il": i.completato_il.isoformat() if i.completato_il else None}


def interventi(db: Session, nave_id: str | None = None, *, aperti: bool = False) -> list[dict]:
    q = db.query(models.Intervento)
    if nave_id:
        q = q.filter_by(nave_id=nave_id)
    if aperti:
        q = q.filter(models.Intervento.stato != "fatto")
    peso = {"alta": 0, "media": 1, "bassa": 2}
    righe = sorted(q.all(), key=lambda i: (i.stato == "fatto", i.scadenza or tempo.tra_giorni(3650), peso.get(i.priorita, 1)))
    return [intervento_dict(db, i) for i in righe]


def ottimizzazione_dict(db: Session, o: models.Ottimizzazione) -> dict:
    nave = db.get(models.Nave, o.nave_id)
    imp = impostazioni(db)
    spesa = _spesa(nave, o.risparmio_g_kwh, nave.motore.mcr_kw * o.carico, imp)
    fine = lambda d: d.isoformat() if d else None
    cambiano = [{**v, "da": o.partenza.get(v["chiave"], 0.0), "a": o.consigliata.get(v["chiave"], 0.0)} for v in leve_dict(nave.motore)]
    return {"id": o.id, "nave_id": o.nave_id, "nave": nave.nome, "carico": o.carico, "stato": o.stato, "partenza": o.partenza, "consigliata": o.consigliata, "regolazioni": cambiano,
            "cambia": any(v["da"] != v["a"] for v in cambiano), "prove": o.prove, "vincoli": o.vincoli, "carta": o.carta, "risparmio_g_kwh": o.risparmio_g_kwh, "incertezza_g_kwh": o.incertezza_g_kwh, "risparmio": _tondo(spesa),
            "risparmio_verificato_g_kwh": o.risparmio_verificato_g_kwh, "simulata": nave.dimostrativa, "creata_il": fine(o.creata_il), "applicata_il": fine(o.applicata_il), "verificata_il": fine(o.verificata_il)}


def ottimizzazioni(db: Session, nave_id: str | None = None, limite: int = 30) -> list[dict]:
    q = db.query(models.Ottimizzazione)
    return [ottimizzazione_dict(db, o) for o in (q.filter_by(nave_id=nave_id) if nave_id else q).order_by(models.Ottimizzazione.creata_il.desc()).limit(limite).all()]
