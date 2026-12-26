"""La politica in una tabella sola: che cosa si fa subito con «Annulla» e che cosa aspetta il «sì» di una persona."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app import models, tempo
from app.errors import errore_http
from app.motore import ricordi
from app.motore.azioni import CONFERMA, ESEGUI_CON_ANNULLA, TipoAzione, Violazione
from app.servizi import analisi, importa, regolazioni, scritture as svc


def _n(v: float, dec: int = 1) -> str:
    return svc._n(v, dec)


def _nave(db: Session, r: models.Azione) -> models.Nave:
    return svc.nave_o_404(db, r.nave_id or r.rif_id)


# ----------------------------------------------------------------------------------------------------------------- annulla


def _annulla_intervento(db, r):
    i = db.get(models.Intervento, r.rif_id)
    if i is None:
        raise errore_http(404, "non_trovato", "L'intervento non c'è già più.")
    if i.versione != 1:
        raise errore_http(409, "cambiato", "L'intervento è stato modificato dopo: eliminalo dalla pagina Interventi.")
    d = db.get(models.Diagnosi, r.parametri.get("diagnosi_id") or "")
    if d is not None and d.stato == "in_lavorazione" and r.parametri.get("stato_diagnosi"):
        d.stato = r.parametri["stato_diagnosi"]
    db.delete(i)


def _annulla_aggiorna(db, r):
    i = db.get(models.Intervento, r.rif_id)
    if i is None:
        raise errore_http(404, "non_trovato", "L'intervento non c'è più.")
    nave = db.get(models.Nave, i.nave_id)
    if (foto := r.parametri.get("foto")) is not None:
        dopo = db.query(models.Misura).filter(models.Misura.nave_id == nave.id, models.Misura.id.not_in(foto["misure"]), models.Misura.origine != "prova").first()
        if dopo is not None:
            raise errore_http(409, "cambiato", "Nel frattempo è arrivata una misura nuova: non posso più tornare indietro.")
        svc.ripristina(db, nave, foto)
        i.completato_il = None
    for k, v in r.parametri["prima"].items():
        setattr(i, k, date.fromisoformat(v) if k == "scadenza" and v else v)
    i.versione += 1


def _annulla_diagnosi(db, r):
    d = db.get(models.Diagnosi, r.rif_id)
    if d is None:
        raise errore_http(404, "non_trovato", "Il problema non c'è più.")
    d.stato, d.nota = r.parametri["prima"]["stato"], r.parametri["prima"]["nota"]
    d.chiusa_il = None if d.stato in analisi.APERTE else d.chiusa_il


def _annulla_prezzo(db, r):
    svc.imposta_prezzo(db, r.rif_id, r.parametri["prima"])
    data = db.get(models.Impostazione, "data_prezzi")
    if data is not None:
        data.valore = {"v": r.parametri["data"]}


def _togli(modello):
    def f(db, r):
        x = db.get(modello, r.rif_id)
        if x is not None:
            db.delete(x)
    return f


def _annulla_ricordo(db, r):
    if r.parametri.get("nome_prima") is not None:
        db.get(models.Utente, r.user_id).nome = r.parametri["nome_prima"]
    x = db.get(models.Ricordo, r.rif_id)
    if x is not None:
        db.delete(x)


# ---------------------------------------------------------------------------------------------------------------- conferma


def _applica(db, r):
    o = db.get(models.Ottimizzazione, r.parametri["ottimizzazione_id"])
    o, mis = regolazioni.applica(db, o)
    nave = _nave(db, r)
    if mis is None:
        return f"Ho segnato la nuova regolazione della {nave.nome}. Il risparmio si conferma con la prossima misura."
    if o.stato == "verificata" and (o.risparmio_verificato_g_kwh or 0) >= analisi.RISPARMIO_MINIMO:
        return f"Regolazione applicata alla {nave.nome}. La misura di controllo simulata conferma {_n(o.risparmio_verificato_g_kwh)} g/kWh in meno: il risparmio è entrato nel conto."
    return f"Regolazione applicata alla {nave.nome}. La misura di controllo simulata non basta ancora a confermare il risparmio: serve un'altra misura."


def _pre_applica(db, r):
    o, nave = db.get(models.Ottimizzazione, r.parametri["ottimizzazione_id"]), db.get(models.Nave, r.nave_id)
    if o is None or nave is None:
        return Violazione("non_trovato", "La regolazione o la nave non ci sono più.")
    if o.stato in ("applicata", "verificata"):
        return Violazione("duplicato", "Questa regolazione è già stata applicata.")
    adesso = {k: float(v) for k, v in (nave.motore.regolazioni or {}).items() if v}
    if adesso != {k: float(v) for k, v in r.parametri["partenza"].items() if v}:
        return Violazione("cambiato", "Nel frattempo le regolazioni del motore sono cambiate: va rifatto il calcolo.")
    nuova = db.query(models.Misura).filter(models.Misura.nave_id == nave.id, models.Misura.presa_il > o.creata_il).first()
    return Violazione("cambiato", "È arrivata una misura più recente: va rifatto il calcolo.") if nuova else None


def _aggiungi_misura(db, r):
    nave, p = _nave(db, r), r.parametri
    v, carico = importa.completa(nave.motore, {"valori": {**p["valori"], "carico": p["carico"]}})
    mis = models.Misura(id=analisi.nuovo_id("mis"), nave_id=nave.id, presa_il=tempo.ora_utc(), origine="mano", carico=carico, valori=v, cilindri=[], regolazioni=dict(nave.motore.regolazioni or {}), creata_il=tempo.ora_utc())
    db.add(mis)
    db.flush()
    trovate = analisi.registra(db, nave, mis)
    from app.servizi.viste import nome_guasto

    return f"Misura aggiunta alla {nave.nome}. " + ("Risulta: " + ", ".join(nome_guasto(d).lower() for d in trovate) + "." if trovate else "Non risultano problemi.")


def _importa(db, r):
    f = db.get(models.FileImportato, r.parametri["file_id"])
    e = importa.importa(db, f, svc.nave_o_404(db, r.parametri["nave_id"]))
    if not e["create"] and not e["saltate"]:
        raise errore_http(422, "niente", e["esito"] + ".")
    return e["esito"] + "."


def _crea_nave(db, r):
    n = svc.crea_nave(db, r.parametri["dati"])
    r.nave_id = n.id
    return f"Ho aggiunto la {n.nome}. Per cominciare carica una misura dalla pagina Dati, o allegala qui."


def _modifica(db, r):
    n = _nave(db, r)
    svc.modifica_nave(db, n, r.parametri["cambi"])
    return f"Ho aggiornato la {n.nome}."


def _pre_modifica(db, r):
    n = db.get(models.Nave, r.nave_id or "")
    if n is None:
        return Violazione("non_trovato", "La nave non c'è più.")
    return Violazione("cambiato", "Nel frattempo i dati della nave sono cambiati: chiedimelo di nuovo.") if any(getattr(n, k) != v for k, v in r.parametri["prima"].items()) else None


def _elimina_nave(db, r):
    n = _nave(db, r)
    nome = n.nome
    svc.elimina_nave(db, n)
    return f"Ho eliminato la {nome} con tutti i suoi dati."


def _elimina_intervento(db, r):
    i = svc.intervento_o_404(db, r.rif_id)
    t, d = i.titolo, db.get(models.Diagnosi, i.diagnosi_id or "")
    if d is not None and d.stato == "in_lavorazione":
        d.stato = "aperta"
    db.delete(i)
    return f"Ho eliminato «{t}»."


def _pre_intervento(db, r):
    i = db.get(models.Intervento, r.rif_id)
    if i is None:
        return Violazione("non_trovato", "L'intervento non c'è più.")
    return Violazione("cambiato", "L'intervento è cambiato nel frattempo: chiedimelo di nuovo.") if i.versione != r.parametri["versione"] else None


def _dimentica(db, r):
    ricordi.elimina(db, r.rif_id, r.user_id)
    return "L'ho dimenticato."


TIPI: dict[str, TipoAzione] = {
    "crea_intervento": TipoAzione(ESEGUI_CON_ANNULLA, "Intervento creato", ("interventi", "diagnosi"), annulla=_annulla_intervento, annullato="Intervento tolto."),
    "aggiorna_intervento": TipoAzione(ESEGUI_CON_ANNULLA, "Intervento aggiornato", ("interventi", "diagnosi", "flotta"), annulla=_annulla_aggiorna),
    "segna_diagnosi": TipoAzione(ESEGUI_CON_ANNULLA, "Problema aggiornato", ("diagnosi", "flotta"), annulla=_annulla_diagnosi),
    "imposta_prezzo": TipoAzione(ESEGUI_CON_ANNULLA, "Prezzo aggiornato", ("impostazioni", "flotta", "diagnosi"), annulla=_annulla_prezzo, annullato="È tornato il prezzo di prima."),
    "crea_rapporto": TipoAzione(ESEGUI_CON_ANNULLA, "Rapporto creato", ("rapporti",), annulla=_togli(models.Rapporto), annullato="Rapporto eliminato."),
    "prepara_messaggio": TipoAzione(ESEGUI_CON_ANNULLA, "Messaggio pronto", ("messaggi",), annulla=_togli(models.MessaggioBordo), annullato="Bozza eliminata."),
    "ricorda": TipoAzione(ESEGUI_CON_ANNULLA, "Ricordo salvato", ("ricordi",), annulla=_annulla_ricordo, annullato="L'ho dimenticato."),
    "applica_regolazione": TipoAzione(CONFERMA, "Applicare la regolazione", ("ottimizza", "flotta", "diagnosi"), esegui=_applica, precondizioni=(_pre_applica,), superabile=True),
    "aggiungi_misura": TipoAzione(CONFERMA, "Aggiungere la misura", ("dati", "flotta", "diagnosi"), esegui=_aggiungi_misura, superabile=True),
    "importa_file": TipoAzione(CONFERMA, "Importare il file", ("dati", "flotta", "diagnosi"), esegui=_importa, superabile=True),
    "crea_nave": TipoAzione(CONFERMA, "Aggiungere la nave", ("flotta",), esegui=_crea_nave, superabile=True),
    "modifica_nave": TipoAzione(CONFERMA, "Modificare la nave", ("flotta",), esegui=_modifica, precondizioni=(_pre_modifica,), superabile=True),
    "elimina_nave": TipoAzione(CONFERMA, "Eliminare la nave", ("flotta", "diagnosi", "interventi", "rapporti"), esegui=_elimina_nave),
    "elimina_intervento": TipoAzione(CONFERMA, "Eliminare l'intervento", ("interventi", "diagnosi"), esegui=_elimina_intervento, precondizioni=(_pre_intervento,)),
    "dimentica": TipoAzione(CONFERMA, "Dimenticare", ("ricordi",), esegui=_dimentica),
}
