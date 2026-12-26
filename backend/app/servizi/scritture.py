"""Le operazioni che cambiano qualcosa. Le usano sia la chat (con «Annulla» o «Conferma») sia le pagine."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app import models, tempo
from app.costanti import LUOGHI, PRIORITA, STATI_DIAGNOSI, STATI_INTERVENTO
from app.dati.guasti import SCHEDE
from app.errors import errore_http
from app.servizi import analisi, regolazioni, viste
from app.tecnica import costi

# ------------------------------------------------------------------------------------------------------- fotografia e ritorno


def fotografia(db: Session, nave: models.Nave) -> dict:
    """Lo stato della nave prima di un'operazione che ne muove altre a catena, per poter tornare esattamente indietro."""
    db.flush()
    ids = lambda t: [r[0] for r in db.query(t.id).filter(t.nave_id == nave.id).all()]
    return {
        "regolazioni": dict(nave.motore.regolazioni or {}), "simulazione": dict(nave.motore.simulazione or {}), "misure": ids(models.Misura), "risparmi": ids(models.Risparmio),
        "diagnosi": {d.id: {"stato": d.stato, "misura_id": d.misura_id, "fiducia": d.fiducia, "gravita": d.gravita, "costo_g_kwh": d.costo_g_kwh, "intensita": d.intensita, "prove": d.prove, "nota": d.nota, "chiusa": bool(d.chiusa_il)} for d in db.query(models.Diagnosi).filter_by(nave_id=nave.id)},
        "ottimizzazioni": {o.id: o.stato for o in db.query(models.Ottimizzazione).filter_by(nave_id=nave.id)},
    }


def ripristina(db: Session, nave: models.Nave, f: dict) -> None:
    nave.motore.regolazioni, nave.motore.simulazione = f["regolazioni"], f["simulazione"]
    db.query(models.Misura).filter(models.Misura.nave_id == nave.id, models.Misura.id.not_in(f["misure"]), models.Misura.origine == "prova").delete(synchronize_session=False)
    db.query(models.Risparmio).filter(models.Risparmio.nave_id == nave.id, models.Risparmio.id.not_in(f["risparmi"])).delete(synchronize_session=False)
    for d in db.query(models.Diagnosi).filter_by(nave_id=nave.id).all():
        prima = f["diagnosi"].get(d.id)
        if prima is None:
            db.delete(d)
            continue
        for k in ("stato", "misura_id", "fiducia", "gravita", "costo_g_kwh", "intensita", "prove", "nota"):
            setattr(d, k, prima[k])
        if not prima["chiusa"]:
            d.chiusa_il = None
    for o in db.query(models.Ottimizzazione).filter_by(nave_id=nave.id).all():
        if f["ottimizzazioni"].get(o.id):
            o.stato = f["ottimizzazioni"][o.id]
    db.flush()


# ----------------------------------------------------------------------------------------------------------------- interventi


def nave_o_404(db: Session, nave_id: str) -> models.Nave:
    n = db.get(models.Nave, nave_id or "")
    if n is None:
        raise errore_http(404, "nave_non_trovata", "Questa nave non c'è.")
    return n


def intervento_o_404(db: Session, i: str) -> models.Intervento:
    r = db.get(models.Intervento, i or "")
    if r is None:
        raise errore_http(404, "intervento_non_trovato", "Questo intervento non c'è più.")
    return r


def _scelta(valore, ammessi, nome):
    if valore not in ammessi:
        raise errore_http(422, "non_valido", f"{nome}: scegli fra {', '.join(a.replace('_', ' ') for a in ammessi)}.")
    return valore


def crea_intervento(db: Session, nave: models.Nave, *, diagnosi: models.Diagnosi | None = None, titolo: str = "", descrizione: str = "", priorita: str | None = None, dove: str | None = None, scadenza: date | None = None) -> models.Intervento:
    s = SCHEDE[diagnosi.guasto] if diagnosi else None
    titolo = " ".join((titolo or "").split())[:200] or (f"{s.rimedio.split('.')[0]}" + (f" (cilindro {diagnosi.cilindro})" if diagnosi.cilindro else "") if s else "")
    if not titolo:
        raise errore_http(422, "titolo", "Che cosa bisogna fare? Dammi un titolo per l'intervento.")
    if scadenza and scadenza < tempo.oggi():
        raise errore_http(422, "scadenza", "La scadenza è già passata: dammi una data da oggi in poi.")
    usd = viste.diagnosi_dict(db, diagnosi, nave)["spesa"]["usd_giorno"] if diagnosi else None
    i = models.Intervento(
        id=analisi.nuovo_id("int"), nave_id=nave.id, diagnosi_id=diagnosi.id if diagnosi else None, titolo=titolo[0].upper() + titolo[1:], descrizione=descrizione or (f"{s.rimedio} Prima: {s.controllo}" if s else ""),
        priorita=_scelta(priorita or (diagnosi.gravita if diagnosi else "media"), PRIORITA, "Priorità"), dove=_scelta(dove or (s.dove if s else "in porto"), LUOGHI, "Dove"), scadenza=scadenza,
        risparmio_usd_giorno=usd, creato_il=tempo.ora_utc(),
    )
    db.add(i)
    if diagnosi and diagnosi.stato == "aperta":
        diagnosi.stato = "in_lavorazione"
    db.flush()
    return i


CAMPI_INTERVENTO = ("titolo", "descrizione", "priorita", "dove", "scadenza", "stato")


def aggiorna_intervento(db: Session, i: models.Intervento, cambi: dict) -> str:
    """Applica i cambi e dice che cosa è successo. Segnarlo «fatto» su una nave dimostrativa simula la misura di controllo."""
    for k, v in cambi.items():
        if k not in CAMPI_INTERVENTO:
            continue
        if k == "stato":
            _scelta(v, STATI_INTERVENTO, "Stato")
        elif k == "priorita":
            _scelta(v, PRIORITA, "Priorità")
        elif k == "dove":
            _scelta(v, LUOGHI, "Dove")
        elif k == "titolo" and not (v or "").strip():
            raise errore_http(422, "titolo", "Il titolo non può essere vuoto.")
        elif k == "scadenza" and isinstance(v, str):
            v = date.fromisoformat(v) if v else None
        setattr(i, k, v)
    i.versione += 1
    db.flush()
    if cambi.get("stato") != "fatto":
        if "stato" in cambi:
            i.completato_il = None
        return ""
    i.completato_il = tempo.ora_utc()
    nave, d = db.get(models.Nave, i.nave_id), db.get(models.Diagnosi, i.diagnosi_id or "")
    if d is None or d.stato == "risolta":
        return ""
    if d.guasto == "carena_sporca":
        return "Il risultato si vedrà dalla velocità nei prossimi rapporti giornalieri: fino ad allora il problema resta aperto."
    if not nave.dimostrativa:
        return "Il problema si chiude quando la prossima misura conferma che è sparito."
    sim = dict(nave.motore.simulazione or {})
    sim["guasti"] = [g for g in sim.get("guasti", []) if not (g["codice"] == d.guasto and g.get("cilindro") == d.cilindro)]
    nave.motore.simulazione = sim
    prima = {r[0] for r in db.query(models.Risparmio.id).filter_by(nave_id=nave.id)}
    analisi.simula_misura(db, nave, motivo="Misura di controllo dopo l'intervento (simulata)")
    nuovo = next((r for r in db.query(models.Risparmio).filter_by(nave_id=nave.id) if r.id not in prima), None)
    if d.stato != "risolta":
        return "La misura di controllo simulata vede ancora il problema."
    if nuovo is None:
        return "La misura di controllo simulata non vede più il problema."
    return "La misura di controllo simulata conferma il risparmio: " + f"{nuovo.g_kwh:.1f}".replace(".", ",") + " g/kWh in meno."


def segna_diagnosi(db: Session, d: models.Diagnosi, stato: str, nota: str = "") -> None:
    _scelta(stato, STATI_DIAGNOSI, "Stato")
    d.stato, d.aggiornata_il = stato, tempo.ora_utc()
    d.nota = nota or d.nota
    d.chiusa_il = tempo.ora_utc() if stato in ("risolta", "ignorata") else None
    db.flush()


# ----------------------------------------------------------------------------------------------------------- prezzi e impostazioni

NOMI_IMPOSTAZIONI = {
    "prezzo_vlsfo": ("Prezzo VLSFO", "$/t", 50, 5000), "prezzo_hsfo": ("Prezzo HSFO", "$/t", 50, 5000), "prezzo_mgo": ("Prezzo MGO", "$/t", 50, 5000), "prezzo_gnl": ("Prezzo GNL", "$/t", 50, 8000),
    "co2_ue_eur": ("CO₂ europea", "€/t", 0, 1000), "cambio_eur_usd": ("Cambio euro-dollaro", "$ per €", 0.5, 2.5),
}


def imposta_prezzo(db: Session, chiave: str, valore: float) -> float:
    """Restituisce il valore di prima."""
    if chiave not in NOMI_IMPOSTAZIONI:
        raise errore_http(422, "impostazione", "Questa impostazione non esiste.")
    nome, unita, lo, hi = NOMI_IMPOSTAZIONI[chiave]
    if not lo <= float(valore) <= hi:
        raise errore_http(422, "valore", f"{nome}: il valore deve stare fra {lo} e {hi} {unita}.".replace("0.5", "0,5").replace("2.5", "2,5"))
    prima = float(viste.impostazioni(db)[chiave])
    for k, v in ((chiave, float(valore)), *([("data_prezzi", tempo.oggi().isoformat())] if chiave.startswith("prezzo") else [])):
        r = db.get(models.Impostazione, k)
        if r is None:
            db.add(models.Impostazione(chiave=k, valore={"v": v}, aggiornata_il=tempo.ora_utc()))
        else:
            r.valore, r.aggiornata_il = {"v": v}, tempo.ora_utc()
    db.flush()
    return prima


# --------------------------------------------------------------------------------------------------------------------- navi


def crea_nave(db: Session, dati: dict) -> models.Nave:
    from app.dati import demo

    nome = " ".join((dati.get("nome") or "").split())[:80]
    if not nome:
        raise errore_http(422, "nome", "Come si chiama la nave?")
    if any(n.nome.casefold() == nome.casefold() for n in db.query(models.Nave).all()):
        raise errore_http(409, "doppione", f"C'è già una nave che si chiama {nome}.")
    try:
        mcr, giri, cil = float(dati["potenza_kw"]), float(dati.get("giri") or 100), int(dati.get("cilindri") or 6)
    except (KeyError, TypeError, ValueError):
        raise errore_http(422, "motore", "Mi serve almeno la potenza massima del motore, in kW.") from None
    if not (300 <= mcr <= 100_000 and 40 <= giri <= 1200 and 3 <= cil <= 20):
        raise errore_http(422, "motore", "Controlla i dati del motore: potenza 300-100.000 kW, 40-1.200 giri, 3-20 cilindri.")
    carb = (dati.get("carburante") or "VLSFO").upper()
    if carb not in costi.CO2:
        raise errore_http(422, "carburante", "Carburante: scegli fra VLSFO, HSFO, MGO e GNL.")
    nave = models.Nave(
        id=analisi.nuovo_id("nave"), nome=nome, tipo=dati.get("tipo") or "altro", anno=dati.get("anno"), portata_dwt=dati.get("portata_dwt"), carburante=carb, giorni_mare_anno=int(dati.get("giorni_mare_anno") or 250),
        quota_ue=min(max(float(dati.get("quota_ue") or 0), 0), 1), direttore=dati.get("direttore"), rotta=[], dimostrativa=False, note=dati.get("note") or "", creata_il=tempo.ora_utc(),
    )
    camme = (dati.get("controllo") or "elettronico") == "camme"
    pmax = float(dati.get("pmax") or (150 if camme else 178))
    turbo = float(dati.get("giri_turbo") or 17_000)
    curva = dati.get("prova_banco")
    if not curva:
        curva = demo.banco(mcr, giri, float(dati.get("sfoc") or (171 if camme else 166)), pmax, pmax - (29 if camme else 25), 4.0, turbo, camme)
        nave.note = (nave.note + " Prova al banco non inserita: sto usando una curva tipica. Per diagnosi affidabili carica quella vera.").strip()
    db.add(nave)
    db.add(models.Motore(
        id=analisi.nuovo_id("mot"), nave=nave, costruttore=dati.get("costruttore") or "MAN B&W", modello=dati.get("modello") or "non indicato", cilindri=cil, alesaggio_mm=int(dati.get("alesaggio_mm") or 600),
        corsa_mm=int(dati.get("corsa_mm") or 2400), mcr_kw=mcr, mcr_giri=giri, controllo="camme" if camme else "elettronico", turbo_modello=dati.get("turbo_modello") or "", turbo_numero=1,
        ordine_scoppio=[], prova_banco=curva, limiti=demo.limiti(pmax, turbo, salita=35 if camme else 40, nox75=15.2 if camme else 13.4), regolazioni={}, simulazione={},
    ))
    db.flush()
    return nave


CAMPI_NAVE = {"nome": str, "tipo": str, "carburante": str, "giorni_mare_anno": int, "quota_ue": float, "direttore": str, "note": str, "velocita_nodi": float, "portata_dwt": int, "anno": int}


def modifica_nave(db: Session, nave: models.Nave, cambi: dict) -> None:
    for k, v in cambi.items():
        if k not in CAMPI_NAVE or v is None:
            continue
        try:
            v = CAMPI_NAVE[k](v)
        except (TypeError, ValueError):
            raise errore_http(422, "non_valido", f"Il valore per «{k.replace('_', ' ')}» non va bene.") from None
        if k == "carburante":
            v = v.upper()
            if v not in costi.CO2:
                raise errore_http(422, "carburante", "Carburante: scegli fra VLSFO, HSFO, MGO e GNL.")
        if k == "quota_ue" and not 0 <= v <= 1 or k == "giorni_mare_anno" and not 1 <= v <= 365:
            raise errore_http(422, "non_valido", "Il valore è fuori dai limiti possibili.")
        if k == "nome" and any(n.nome.casefold() == v.casefold() and n.id != nave.id for n in db.query(models.Nave).all()):
            raise errore_http(409, "doppione", f"C'è già una nave che si chiama {v}.")
        setattr(nave, k, v)
    db.flush()


def elimina_nave(db: Session, nave: models.Nave) -> None:
    # Le azioni in chat su questa nave si chiudono: non c'è più niente da annullare o confermare, e rifarle non è un doppione
    ora = tempo.ora_utc()
    for a in db.query(models.Azione).filter(models.Azione.nave_id == nave.id, models.Azione.stato.in_(("eseguita", "confermata", "in_attesa"))):
        a.chiave_operazione, a.scade_il = None, ora
        if a.stato == "in_attesa":
            a.stato, a.esito_codice, a.decisa_il, a.origine_decisione = "scaduta", "scaduta", ora, "sistema"
    for t in (models.Misura, models.RapportoGiornaliero, models.Diagnosi, models.Intervento, models.Ottimizzazione, models.Risparmio, models.Rapporto, models.MessaggioBordo):
        db.query(t).filter(t.nave_id == nave.id).delete(synchronize_session=False)
    db.delete(nave)
    db.flush()


# --------------------------------------------------------------------------------------------------------- rapporti e messaggi


def _n(v: float | None, dec: int = 0) -> str:
    if v is None:
        return "—"
    t = f"{v:,.{dec}f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return t.replace("-", "−")


def crea_rapporto(db: Session, nave: models.Nave | None) -> models.Rapporto:
    imp = viste.impostazioni(db)
    base = {"creato_il": tempo.ora_utc().isoformat(), "prezzi": {k: imp[k] for k in (*NOMI_IMPOSTAZIONI, "data_prezzi")}}
    if nave is None:
        f = viste.flotta(db)
        for n in f["navi"]:
            n.pop("rotta", None)
        contenuto = {**base, "flotta": f, "diagnosi": [viste.diagnosi_dict(db, d, imp=imp) for d in viste.diagnosi_aperte(db)], "interventi": viste.interventi(db, aperti=True), "risparmi": viste.risparmi(db, imp=imp)}
        titolo = f"Rapporto della flotta, {tempo.data_estesa(tempo.oggi(), con_anno=True)}"
    else:
        d = viste.dettaglio(db, nave)
        d.pop("rotta", None)
        ott = viste.ottimizzazioni(db, nave.id, 1)
        contenuto = {**base, "nave": d, "andamento": viste.andamento(db, nave, "sfoc"), "interventi": viste.interventi(db, nave.id, aperti=True), "ottimizzazione": {k: v for k, v in ott[0].items() if k not in ("carta", "prove")} if ott else None}
        titolo = f"{nave.nome}: rapporto del motore, {tempo.data_estesa(tempo.oggi(), con_anno=True)}"
    r = models.Rapporto(id=analisi.nuovo_id("rap"), nave_id=nave.id if nave else None, titolo=titolo, tipo="nave" if nave else "flotta", contenuto=contenuto, creato_il=tempo.ora_utc())
    db.add(r)
    db.flush()
    return r


def prepara_messaggio(db: Session, nave: models.Nave, *, argomento: str = "stato", testo: str = "", diagnosi: models.Diagnosi | None = None, ottimizzazione: models.Ottimizzazione | None = None) -> models.MessaggioBordo:
    """Il testo per il direttore di macchina. Resta una bozza: Navi non spedisce nulla."""
    saluto = f"Gentile {nave.direttore}," if nave.direttore else "Gentile direttore di macchina,"
    if ottimizzazione is not None:
        o = viste.ottimizzazione_dict(db, ottimizzazione)
        oggetto = f"{nave.nome}: nuove regolazioni del motore"
        corpo = f"dai dati del motore risulta che si possono risparmiare circa {_n(o['risparmio_g_kwh'], 1)} g/kWh (±{_n(o['incertezza_g_kwh'], 1)}), restando nei limiti. Questi sono i passi:\n\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(regolazioni.scheda_direttore(o), 1)) + "\n\nLa decisione finale è vostra: se qualcosa non torna, non procedete e fateci sapere."
    elif diagnosi is not None:
        d = viste.diagnosi_dict(db, diagnosi, nave)
        oggetto = f"{nave.nome}: {d['nome'].lower()}"
        segni = "; ".join(f"{p['nome'].lower()} {'+' if p['scarto'] > 0 else ''}{_n(p['scarto'], 1 if abs(p['scarto']) < 10 else 0)} {p['unita']}" for p in d["prove"][:4])
        corpo = f"dall'ultima misura il motore indica: {d['nome'].lower()} (fiducia {_n(d['fiducia'] * 100)}%).\n\nSegnali: {segni}.\nPrima di intervenire: {d['controllo']}\nRimedio: {d['rimedio']} ({d['dove']}, {d['durata']}).\nQuando: {d['urgenza']}.\n\nPotete confermarci quando prevedete di farlo?"
    elif testo.strip():
        oggetto, corpo = f"{nave.nome}: comunicazione dall'ufficio", testo.strip()
    else:
        r = viste.riassunto(db, nave)
        oggetto = f"{nave.nome}: situazione del motore"
        elenco = "\n".join(f"- {p['nome']}" for p in r["problemi"]) or "- nessun problema aperto"
        corpo = f"questa è la situazione dall'ultima misura.\n\nConsumo: {_n(r['sfoc'], 1)} g/kWh, il motore da nuovo ne faceva {_n(r['sfoc_atteso'], 1)}.\n\nProblemi aperti:\n{elenco}\n\nPotete mandarci la prossima misura completa appena il mare è calmo?"
    m = models.MessaggioBordo(id=analisi.nuovo_id("msgb"), nave_id=nave.id, oggetto=oggetto[:200], testo=f"{saluto}\n\n{corpo}\n\nGrazie e buon lavoro.", creato_il=tempo.ora_utc())
    db.add(m)
    db.flush()
    return m
