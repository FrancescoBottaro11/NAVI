"""Il giro completo di una misura: ISO → confronto con la prova al banco → diagnosi → spreco → verifica dei risparmi promessi."""

from __future__ import annotations

import uuid
from datetime import datetime

import numpy as np
from sqlalchemy.orm import Session

from app import models, tempo
from app.dati.guasti import SCHEDE
from app.tecnica import costi, diagnosi as diag, iso, simulatore
from app.tecnica.curve import CurvaBanco
from app.tecnica.gemello import effetti, leve
from app.tecnica.grandezze import CANALI, GRANDEZZE

ESSENZIALI = ("sfoc", "pmax", "pcomp", "pscav", "t_scarico")
APERTE = ("aperta", "in_lavorazione")
RISPARMIO_MINIMO = 0.4  # g/kWh: sotto, non si può dire che sia un risparmio
SCORRIMENTO_SPORCO = 5.0  # % di velocità persa


def nuovo_id(prefisso: str) -> str:
    return f"{prefisso}_{uuid.uuid4().hex[:12]}"


def _controlli(v: dict, carico: float, cilindri: list) -> list[str]:
    """Dati impossibili o mancanti: si dicono prima di fidarsi della diagnosi."""
    avvisi = []
    if v.get("pmax") and v.get("pcomp") and v["pcomp"] >= v["pmax"]:
        avvisi.append("La pressione di compressione è più alta della massima: i due valori sembrano scambiati.")
    if v.get("sfoc") and not 140 <= v["sfoc"] <= 260:
        avvisi.append("Il consumo specifico è fuori da ogni valore possibile: controlla potenza e portata del carburante.")
    if v.get("pscav") and carico > 0.5 and v["pscav"] < 1.6:
        avvisi.append("La pressione dell'aria di lavaggio è troppo bassa per questo carico: forse è relativa e non assoluta.")
    mancano = [GRANDEZZE[k].nome.lower() for k in ESSENZIALI if v.get(k) is None]
    if mancano:
        avvisi.append("Mancano: " + ", ".join(mancano) + ". La diagnosi è meno sicura.")
    if not cilindri:
        avvisi.append("Mancano i dati dei singoli cilindri.")
    return avvisi


def analizza(m: models.Motore, valori: dict, cilindri: list[dict], carico: float, regolazioni: dict) -> tuple[dict, list[diag.Trovato]]:
    curva = CurvaBanco(m.prova_banco)
    corretti = iso.a_iso(valori)
    scost = curva.scostamenti(corretti, carico)
    atteso = {k: v for k, v in curva.tutto(carico).items() if k in CANALI}
    # L'effetto delle regolazioni cambiate apposta non è un guasto
    insieme = leve(m.costruttore, m.controllo)
    x = np.array([[float((regolazioni or {}).get(v.chiave, 0.0)) for v in insieme]])
    deriva = min(scost.get("pmax", 0.0) - (float(x[0, 0]) if insieme[0].chiave in ("pmax", "vit") else 0.0), 0.0)
    e = effetti(x, insieme, carico, atteso.get("pscav") or 3.0, deriva=deriva)
    puliti = {k: s - float(e[k][0]) if k in e else s for k, s in scost.items()}
    trovati = diag.diagnosi_motore(puliti, simulatore.scala_carico(curva, carico))
    # Un anticipo basso già compensato dalla regolazione non è più un problema da risolvere
    trovati = [t for t in trovati if not (t.guasto == "anticipo_basso" and scost.get("pmax", 0) > -3)]
    trovati += diag.diagnosi_cilindri(cilindri)
    misura_dubbia = next((t for t in trovati if SCHEDE[t.guasto].famiglia == "misura" and t.cilindro is None), None)
    consumo_su = scost.get("sfoc")
    if misura_dubbia is not None:
        misura_dubbia.costo_g_kwh = 0.0
    spreco = 0.0 if consumo_su is None or misura_dubbia is not None or consumo_su < (0.5 if trovati else GRANDEZZE["sfoc"].sigma) else consumo_su
    spiegato = sum(t.costo_g_kwh for t in trovati)
    if spiegato > spreco > 0:  # il conto non può superare quello misurato
        for t in trovati:
            t.costo_g_kwh *= spreco / spiegato
        spiegato = spreco
    avvisi = _controlli(valori, carico, cilindri)
    if m.costruttore.lower().startswith(("wingd", "wärtsilä", "wartsila")):
        avvisi.append("Correzione ISO approssimata: il costruttore non pubblica i suoi coefficienti.")
    analisi = {
        "iso": {k: round(corretti[k], 3) for k in CANALI if corretti.get(k) is not None}, "atteso": {k: round(v, 3) for k, v in atteso.items()},
        "scostamenti": {k: round(v, 3) for k, v in scost.items()}, "spreco_g": round(spreco, 2), "consumo_su": round(consumo_su, 2) if consumo_su is not None else None,
        "spiegato_g": round(min(spiegato, spreco), 2), "affidabile": misura_dubbia is None and not any("impossibil" in a or "scambiat" in a or "fuori da ogni" in a for a in avvisi), "avvisi": avvisi,
    }
    return analisi, trovati


def registra(db: Session, nave: models.Nave, mis: models.Misura, *, quando: datetime | None = None) -> list[models.Diagnosi]:
    """Analizza la misura, la salva e aggiorna diagnosi e risparmi. `quando` serve alla storia dimostrativa."""
    quando = quando or tempo.ora_utc()
    mis.analisi, trovati = analizza(nave.motore, mis.valori, mis.cilindri, mis.carico, mis.regolazioni)
    db.flush()
    precedente = (
        db.query(models.Misura).filter(models.Misura.nave_id == nave.id, models.Misura.presa_il < mis.presa_il, models.Misura.id != mis.id).order_by(models.Misura.presa_il.desc()).first()
    )
    piu_recente = db.query(models.Misura.id).filter(models.Misura.nave_id == nave.id, models.Misura.presa_il > mis.presa_il).first() is None
    if not piu_recente:  # una misura vecchia arricchisce la storia, non cambia lo stato di oggi
        return []
    aperte = db.query(models.Diagnosi).filter(models.Diagnosi.nave_id == nave.id, models.Diagnosi.stato.in_((*APERTE, "ignorata")), models.Diagnosi.guasto != "carena_sporca").all()
    viste = []
    for t in trovati:
        d = next((x for x in aperte if x.guasto == t.guasto and x.cilindro == t.cilindro), None)
        if d is None:
            d = models.Diagnosi(id=nuovo_id("dia"), nave_id=nave.id, guasto=t.guasto, cilindro=t.cilindro, stato="aperta", aperta_il=quando, aggiornata_il=quando)
            db.add(d)
        d.misura_id, d.fiducia, d.gravita, d.costo_g_kwh, d.intensita, d.prove, d.aggiornata_il = mis.id, round(t.fiducia, 3), diag.gravita(t), round(t.costo_g_kwh, 2), round(t.intensita, 2), t.prove, quando
        viste.append(d)
    for d in aperte:
        visibile = any(c.get("n") == d.cilindro for c in mis.cilindri or []) if d.cilindro else diag.osservabile(d.guasto, mis.analisi["scostamenti"])
        if d not in viste and d.stato != "ignorata" and visibile:  # se non è stato misurato, il problema resta aperto
            d.stato, d.chiusa_il, d.aggiornata_il = "risolta", quando, quando
            _verifica_intervento(db, nave, mis, precedente, d)
    _verifica_regolazione(db, nave, mis, quando)
    db.flush()
    return viste


def _g_misurati(prima: models.Misura | None, dopo: models.Misura) -> float | None:
    if prima is None or not (prima.analisi.get("affidabile") and dopo.analisi.get("affidabile")):
        return None
    a, b = prima.analisi.get("consumo_su"), dopo.analisi.get("consumo_su")
    return None if a is None or b is None else a - b


def _conto(db: Session, nave: models.Nave, mis: models.Misura, origine: str, origine_id: str | None, descrizione: str, g: float) -> None:
    t = costi.tonnellate_giorno(costi.g_kwh_reali(g, nave.carburante), nave.motore.mcr_kw * mis.carico)
    db.add(models.Risparmio(id=nuovo_id("ris"), nave_id=nave.id, origine=origine, origine_id=origine_id, descrizione=descrizione[:200], g_kwh=round(g, 2), t_giorno=round(t, 3), dal=tempo.locale(mis.presa_il).date()))


def _verifica_intervento(db: Session, nave: models.Nave, mis: models.Misura, prima: models.Misura | None, d: models.Diagnosi) -> None:
    """Il risparmio entra nel conto solo se c'è un intervento fatto e la misura dopo lo conferma."""
    i = db.query(models.Intervento).filter_by(diagnosi_id=d.id, stato="fatto").first()
    g = _g_misurati(prima, mis)
    if i is not None and g is not None and g >= RISPARMIO_MINIMO:
        _conto(db, nave, mis, "intervento", i.id, i.titolo, g)


def _verifica_regolazione(db: Session, nave: models.Nave, mis: models.Misura, quando: datetime) -> None:
    o = db.query(models.Ottimizzazione).filter_by(nave_id=nave.id, stato="applicata").order_by(models.Ottimizzazione.applicata_il.desc()).first()
    if o is None or mis.presa_il < (o.applicata_il or mis.presa_il) or (mis.regolazioni or {}) != {k: v for k, v in o.consigliata.items() if v}:
        return
    prima = db.get(models.Misura, o.misura_id) if o.misura_id else None
    g = _g_misurati(prima, mis)
    if g is None:
        return
    o.stato, o.misura_verifica_id, o.risparmio_verificato_g_kwh, o.verificata_il = "verificata", mis.id, round(g, 2), quando
    if g >= RISPARMIO_MINIMO:
        _conto(db, nave, mis, "regolazione", o.id, "Nuova regolazione del motore", g)


def scorrimento_recente(db: Session, nave_id: str, giorni: int = 21) -> float | None:
    """Velocità persa dalla carena: mediana dei giorni con mare calmo."""
    righe = (
        db.query(models.RapportoGiornaliero.scorrimento_pct)
        .filter(models.RapportoGiornaliero.nave_id == nave_id, models.RapportoGiornaliero.scorrimento_pct.is_not(None), models.RapportoGiornaliero.vento_beaufort <= 5)
        .order_by(models.RapportoGiornaliero.giorno.desc()).limit(giorni).all()
    )
    return float(np.median([r[0] for r in righe])) if len(righe) >= 5 else None


def costo_carena(nave: models.Nave, scorr: float, carico: float) -> float:
    """t/giorno in più: a velocità costante la potenza cresce circa con il cubo della velocità persa, oltre il 2% normale."""
    m = nave.motore
    sfoc = CurvaBanco(m.prova_banco).a("sfoc", carico) or 170
    return costi.tonnellate_giorno(costi.g_kwh_reali(sfoc, nave.carburante), m.mcr_kw * carico) * (1 - (1 - max(scorr - 2, 0) / 100) ** 3)


def controlla_carena(db: Session, nave: models.Nave, quando: datetime) -> None:
    db.flush()
    s = scorrimento_recente(db, nave.id)
    d = db.query(models.Diagnosi).filter(models.Diagnosi.nave_id == nave.id, models.Diagnosi.guasto == "carena_sporca", models.Diagnosi.stato.in_(APERTE)).first()
    if s is None or s < SCORRIMENTO_SPORCO:
        if d is not None:
            d.stato, d.chiusa_il = "risolta", quando
        return
    if d is None:
        d = models.Diagnosi(id=nuovo_id("dia"), nave_id=nave.id, guasto="carena_sporca", stato="aperta", aperta_il=quando, aggiornata_il=quando)
        db.add(d)
    d.fiducia, d.gravita, d.costo_g_kwh, d.intensita, d.aggiornata_il = 0.85, "alta", 0.0, round(s, 2), quando
    d.prove = [{"chiave": "scorrimento", "nome": "Velocità persa a parità di potenza", "scarto": round(s, 1), "unita": "%", "peso": round(s, 1)}]


def simula_misura(db: Session, nave: models.Nave, *, motivo: str) -> models.Misura:
    """Solo navi dimostrative: la misura di controllo che a bordo si farebbe dopo un intervento o una regolazione."""
    ultima = db.query(models.Misura).filter_by(nave_id=nave.id).order_by(models.Misura.presa_il.desc()).first()
    quando = max(tempo.ora_utc(), ultima.presa_il + (ultima.presa_il - ultima.presa_il))
    amb = {k: ultima.valori[k] for k in ("t_aria", "t_acqua", "p_ambiente", "pci") if ultima.valori.get(k) is not None}
    n = db.query(models.Misura).filter_by(nave_id=nave.id).count()
    v, c = simulatore.misura(nave.motore, ultima.carico, nave.motore.regolazioni, amb, int(nave.motore.simulazione.get("seme", 0)) * 1000 + n + 500)
    mis = models.Misura(id=nuovo_id("mis"), nave_id=nave.id, presa_il=quando, origine="prova", nome_file=motivo[:200], carico=ultima.carico, valori=v, cilindri=c, regolazioni=dict(nave.motore.regolazioni or {}), creata_il=quando)
    db.add(mis)
    db.flush()
    registra(db, nave, mis)
    return mis
