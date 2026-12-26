"""Registro delle azioni, «Annulla» e «Conferma» (come `toof_azioni`).

La politica sta in UNA tabella, `tipi_azione.TIPI`: per ogni tipo dice se si esegue subito con «Annulla» o se serve il «sì» di una
persona. Il modello non decide mai la politica. «Annulla» e la conferma valgono 24 ore.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import timedelta
from collections.abc import Callable

from sqlalchemy import update
from sqlalchemy.orm import Session

from app import models, tempo
from app.errors import errore_http, messaggio_http
from app.motore import registro, turno

logger = logging.getLogger(__name__)

ESEGUI_CON_ANNULLA = "esegui_con_annulla"
CONFERMA = "conferma"

DURATA_ANNULLA = timedelta(hours=24)
DURATA_CONFERMA = timedelta(hours=24)
DURATA_ESECUZIONE_MAX = timedelta(minutes=5)  # oltre, un'esecuzione rimasta a metà passa in errore
IN_ESECUZIONE = "in_esecuzione"
PULSANTE, TESTO, SISTEMA = "pulsante", "testo", "sistema"

STATI_DECISI = ("confermata", "rifiutata", "annullata", "scaduta", "superata", "errore")


@dataclass(frozen=True)
class Violazione:
    """Una precondizione che non regge più al momento della conferma."""

    codice: str  # cambiato | non_trovato | duplicato | scaduta
    messaggio: str


@dataclass(frozen=True)
class TipoAzione:
    politica: str
    titolo: str  # intestazione della scheda in chat
    aree: tuple[str, ...]  # che cosa si aggiorna nell'interfaccia quando succede
    # CONFERMA: esegue davvero e restituisce il testo dell'esito
    esegui: Callable[[Session, models.Azione], str] | None = None
    # ESEGUI_CON_ANNULLA: toglie ciò che era stato fatto
    annulla: Callable[[Session, models.Azione], None] | None = None
    annullato: str = "Annullato: è tutto come prima."
    precondizioni: tuple[Callable[[Session, models.Azione], Violazione | None], ...] = ()
    # Una proposta nuova sullo stesso oggetto prende il posto di quella vecchia
    superabile: bool = False


def tipo_di(riga: models.Azione) -> TipoAzione | None:
    from app.motore.tipi_azione import TIPI

    return TIPI.get(riga.tipo)


def politica(tipo: str) -> str | None:
    from app.motore.tipi_azione import TIPI

    t = TIPI.get(tipo)
    return t.politica if t else None


def _nuovo_id() -> str:
    return f"az_{uuid.uuid4().hex[:12]}"


def _riga(db: Session, *, user_id: str, chat_id: str, tipo: str, stato: str, etichetta: str, rif_tipo: str, rif_id: str, parametri: dict,
          nave_id: str | None, dettagli: list[dict] | None, chiave: str | None, durata: timedelta, dettaglio: str | None = None) -> models.Azione:
    ora = tempo.ora_utc()
    riga = models.Azione(
        id=_nuovo_id(), chat_id=chat_id, user_id=user_id, turno_id=turno.turno_corrente(), tipo=tipo, parametri=parametri, stato=stato,
        rif_tipo=rif_tipo, rif_id=rif_id, nave_id=nave_id, etichetta=etichetta[:300], dettagli=dettagli or [], creata_il=ora,
        scade_il=ora + durata, chiave_operazione=chiave, esito_dettaglio=registro.tronca(dettaglio),
        esito_codice="ok" if stato == "eseguita" else None,
    )
    db.add(riga)
    db.flush()
    return riga


def registra_eseguita(db: Session, *, user_id: str, chat_id: str, tipo: str, etichetta: str, rif_tipo: str, rif_id: str, parametri: dict | None = None,
                      nave_id: str | None = None, dettagli: list[dict] | None = None, chiave: str | None = None, dettaglio: str | None = None) -> models.Azione:
    """La riga di un'azione già fatta, che si può annullare."""
    return _riga(db, user_id=user_id, chat_id=chat_id, tipo=tipo, stato="eseguita", etichetta=etichetta, rif_tipo=rif_tipo, rif_id=rif_id,
                 parametri=parametri or {}, nave_id=nave_id, dettagli=dettagli, chiave=chiave, durata=DURATA_ANNULLA, dettaglio=dettaglio)


def proponi_o_riusa(db: Session, *, user_id: str, chat_id: str, tipo: str, etichetta: str, rif_tipo: str, rif_id: str, parametri: dict,
                    nave_id: str | None = None, dettagli: list[dict] | None = None, chiave: str | None = None) -> tuple[models.Azione, bool]:
    """L'unica via per creare una proposta. Se ce n'è una identica in attesa la riusa; se ne esiste una diversa sullo stesso oggetto,
    la vecchia diventa `superata` e non si può più confermare. Restituisce (riga, era già lì)."""
    in_attesa = in_attesa_della_chat(db, chat_id, user_id)
    for r in in_attesa:
        if r.tipo == tipo and (r.rif_id or "") == (rif_id or "") and r.parametri == parametri:
            return r, True
    nuova = _riga(db, user_id=user_id, chat_id=chat_id, tipo=tipo, stato="in_attesa", etichetta=etichetta, rif_tipo=rif_tipo, rif_id=rif_id,
                  parametri=parametri, nave_id=nave_id, dettagli=dettagli, chiave=chiave, durata=DURATA_CONFERMA)
    from app.motore.tipi_azione import TIPI

    if TIPI[tipo].superabile and rif_id:
        for r in in_attesa:
            if r.tipo == tipo and r.rif_tipo == rif_tipo and r.rif_id == rif_id:
                db.execute(
                    update(models.Azione).where(models.Azione.id == r.id, models.Azione.stato == "in_attesa")
                    .values(stato="superata", decisa_il=tempo.ora_utc(), origine_decisione=SISTEMA, esito_codice="superata",
                            esito_dettaglio="Sostituita da una proposta più recente.", superata_da=nuova.id)
                )
                db.refresh(r)
    return nuova, False


# ---------------------------------------------------------------------------------------------------------------- lettura


def _scaduta(riga: models.Azione) -> bool:
    return riga.scade_il is not None and riga.scade_il < tempo.ora_utc()


def _aggiorna_scadenza(riga: models.Azione) -> None:
    if riga.stato == "in_attesa" and _scaduta(riga):
        riga.stato, riga.decisa_il, riga.esito_codice, riga.origine_decisione = "scaduta", tempo.ora_utc(), "scaduta", SISTEMA
        riga.esito_dettaglio = "Sono passate 24 ore senza una risposta: se serve ancora, chiedimelo di nuovo."
    elif riga.stato == IN_ESECUZIONE and riga.decisa_il is not None and riga.decisa_il + DURATA_ESECUZIONE_MAX < tempo.ora_utc():
        riga.stato, riga.esito_codice, riga.origine_decisione = "errore", "errore", SISTEMA
        riga.esito_dettaglio = "Esecuzione interrotta."


def carica(db: Session, azione_id: str, user_id: str) -> models.Azione:
    riga = db.get(models.Azione, azione_id or "")
    if riga is None or riga.user_id != user_id:
        raise errore_http(404, "non_trovata", "Azione non trovata.")
    _aggiorna_scadenza(riga)
    return riga


def in_attesa_della_chat(db: Session, chat_id: str, user_id: str) -> list[models.Azione]:
    righe = (
        db.query(models.Azione)
        .filter(models.Azione.chat_id == chat_id, models.Azione.user_id == user_id, models.Azione.stato == "in_attesa")
        .order_by(models.Azione.creata_il).all()
    )
    for r in righe:
        _aggiorna_scadenza(r)
    return [r for r in righe if r.stato == "in_attesa"]


def tutte_in_attesa(db: Session, user_id: str) -> list[models.Azione]:
    """Le proposte ancora da decidere in tutte le chat: per il riepilogo «Oggi»."""
    righe = db.query(models.Azione).filter(models.Azione.user_id == user_id, models.Azione.stato == "in_attesa").order_by(models.Azione.creata_il).all()
    for r in righe:
        _aggiorna_scadenza(r)
    return [r for r in righe if r.stato == "in_attesa"]


def presentate_nell_ultimo_messaggio(db: Session, chat_id: str) -> set[str]:
    ultimo = (
        db.query(models.Messaggio).filter(models.Messaggio.chat_id == chat_id, models.Messaggio.ruolo == "navi")
        .order_by(models.Messaggio.creato_il.desc(), models.Messaggio.posizione.desc()).first()
    )
    return {a["azione_id"] for a in ((ultimo.azioni if ultimo else None) or []) if isinstance(a, dict) and a.get("azione_id")}


def proposte_attive(db: Session, chat_id: str, user_id: str) -> list[models.Azione]:
    """Le proposte che un «sì» o un «no» scritto può decidere: in attesa e mostrate nell'ultimo messaggio di Navi. Le altre si decidono
    solo con il pulsante."""
    presentate = presentate_nell_ultimo_messaggio(db, chat_id)
    return [r for r in in_attesa_della_chat(db, chat_id, user_id) if r.id in presentate]


def recenti_della_chat(db: Session, chat_id: str, user_id: str, limite: int = 8) -> list[dict]:
    """Le ultime azioni della chat con il loro esito, per il contesto del modello: anche quelle decise col pulsante, che in chat non
    lasciano messaggi."""
    righe = (
        db.query(models.Azione)
        .filter(models.Azione.chat_id == chat_id, models.Azione.user_id == user_id, models.Azione.stato.in_(("eseguita", *STATI_DECISI)))
        .order_by(models.Azione.creata_il.desc()).limit(limite).all()
    )
    return [
        {"azione_id": r.id, "tipo": r.tipo, "descrizione": r.etichetta, "stato": r.stato, "esito": r.esito_dettaglio, "nave_id": r.nave_id,
         "rif_id": r.rif_id, "annullabile": annullabile(r)}
        for r in righe
    ]


def stato_azioni(db: Session, ids: list[str]) -> dict[str, models.Azione]:
    if not ids:
        return {}
    righe = db.query(models.Azione).filter(models.Azione.id.in_(ids)).all()
    for r in righe:
        _aggiorna_scadenza(r)
    return {r.id: r for r in righe}


def annullabile(riga: models.Azione) -> bool:
    return riga.stato == "eseguita" and politica(riga.tipo) == ESEGUI_CON_ANNULLA and not _scaduta(riga)


def scheda(riga: models.Azione) -> dict:
    """L'azione come la vede l'interfaccia, sempre con lo stato di adesso."""
    t = tipo_di(riga)
    return {
        "azione_id": riga.id, "tipo": riga.tipo, "titolo": t.titolo if t else riga.tipo, "etichetta": riga.etichetta, "dettagli": riga.dettagli or [],
        "stato": riga.stato, "annullabile": annullabile(riga), "esito": riga.esito_dettaglio, "nave_id": riga.nave_id, "rif_tipo": riga.rif_tipo,
        "rif_id": riga.rif_id, "aree": list(t.aree) if t else [], "creata_il": riga.creata_il.isoformat(),
        "scade_il": riga.scade_il.isoformat() if riga.scade_il else None,
    }


# ---------------------------------------------------------------------------------------------------------------- decisioni


def _transizione(db: Session, riga: models.Azione, da: str, a: str, *, origine: str, codice: str | None = None, dettaglio: str | None = None) -> bool:
    """Cambio di stato condizionato (`UPDATE … WHERE stato = da`): vero solo per chi lo cambia davvero."""
    valori: dict = {"stato": a, "decisa_il": tempo.ora_utc(), "origine_decisione": origine}
    if codice:
        valori["esito_codice"] = codice
    if dettaglio:
        valori["esito_dettaglio"] = registro.tronca(dettaglio)
    toccate = db.execute(update(models.Azione).where(models.Azione.id == riga.id, models.Azione.stato == da).values(**valori)).rowcount
    if toccate:
        turno.salva(db)
    db.refresh(riga)
    return bool(toccate)


def conferma(db: Session, azione_id: str, user_id: str, origine: str = PULSANTE) -> models.Azione:
    """Esegue davvero ciò che era in attesa. Prima ricontrolla sui dati di adesso che la proposta regga ancora."""
    riga = carica(db, azione_id, user_id)
    if riga.stato == "scaduta":
        turno.salva(db)
        raise errore_http(409, "scaduta", riga.esito_dettaglio or "La proposta è scaduta: chiedimela di nuovo.")
    if riga.stato == "superata":
        raise errore_http(409, "superata", "C'è una proposta più recente su questo: usa quella.")
    if riga.stato == IN_ESECUZIONE:
        return riga  # un'altra richiesta la sta già eseguendo: nessuna seconda esecuzione
    if riga.stato != "in_attesa":
        raise errore_http(409, "gia_decisa", "Questa proposta è già stata decisa.")
    t = tipo_di(riga)
    if t is None or t.esegui is None:
        raise errore_http(409, "non_confermabile", "Questa azione non si può confermare.")
    for controllo in t.precondizioni:
        v = controllo(db, riga)
        if v is not None:
            _transizione(db, riga, "in_attesa", "scaduta" if v.codice == "scaduta" else "errore", origine=origine, codice=v.codice, dettaglio=v.messaggio)
            raise errore_http(404 if v.codice == "non_trovato" else 409, v.codice, v.messaggio)
    if not _transizione(db, riga, "in_attesa", IN_ESECUZIONE, origine=origine):
        if riga.stato == IN_ESECUZIONE:
            return riga
        raise errore_http(409, "gia_decisa", "Questa proposta è già stata decisa.")
    try:
        with turno.transazione_turno(), turno.savepoint(db):  # se fallisce si annulla solo questa, non il turno in corso
            testo = t.esegui(db, riga)
    except Exception as exc:  # noqa: BLE001 - l'esito resta nel registro
        stato_http = getattr(exc, "status_code", None)
        riga.stato = "errore"
        riga.decisa_il, riga.origine_decisione = tempo.ora_utc(), origine
        riga.esito_codice = {404: "non_trovato", 409: "cambiato", 422: "non_valido"}.get(stato_http, "errore")
        riga.esito_dettaglio = registro.tronca(messaggio_http(exc) or "Non sono riuscito a farlo: non ho cambiato nulla.")
        turno.salva(db)
        if stato_http is None:
            logger.exception("Conferma di %s non riuscita", riga.tipo)
            raise errore_http(409, "errore", riga.esito_dettaglio) from exc
        raise
    riga.stato, riga.esito_codice, riga.esito_dettaglio = "confermata", "ok", registro.tronca(testo)
    riga.decisa_il, riga.origine_decisione = tempo.ora_utc(), origine
    turno.salva(db)
    return riga


def rifiuta(db: Session, azione_id: str, user_id: str, origine: str = PULSANTE) -> models.Azione:
    riga = carica(db, azione_id, user_id)
    if riga.stato != "in_attesa" or not _transizione(db, riga, "in_attesa", "rifiutata", origine=origine, dettaglio="Va bene, non faccio nulla."):
        raise errore_http(409, "gia_decisa", "Questa proposta è già stata decisa.")
    return riga


def annulla(db: Session, azione_id: str, user_id: str, origine: str = PULSANTE) -> models.Azione:
    """Toglie ciò che Navi aveva fatto, finché è possibile."""
    riga = carica(db, azione_id, user_id)
    t = tipo_di(riga)
    if riga.stato == "annullata":
        raise errore_http(409, "gia_annullata", "È già stato annullato.")
    if riga.stato != "eseguita" or t is None or t.annulla is None:
        raise errore_http(409, "non_annullabile", "Questa azione non si può annullare.")
    if _scaduta(riga):
        raise errore_http(409, "scaduta", "Sono passate più di 24 ore: non posso più annullarla.")
    with turno.transazione_turno(), turno.savepoint(db):
        t.annulla(db, riga)
    riga.stato, riga.esito_codice, riga.esito_dettaglio = "annullata", "ok", t.annullato
    riga.decisa_il, riga.origine_decisione = tempo.ora_utc(), origine
    turno.salva(db)
    return riga


def chiudi_in_attesa_della_chat(db: Session, chat_id: str, user_id: str) -> None:
    """Svuotare o eliminare una chat chiude le sue proposte: un «sì» dopo non esegue nulla."""
    for r in in_attesa_della_chat(db, chat_id, user_id):
        db.execute(
            update(models.Azione).where(models.Azione.id == r.id, models.Azione.stato == "in_attesa")
            .values(stato="rifiutata", decisa_il=tempo.ora_utc(), origine_decisione=SISTEMA, esito_dettaglio="Chiusa insieme alla chat.")
        )
        db.refresh(r)


# --------------------------------------------------------------------------------------------------------- «sì» e «no» a parole

_RX_SI = re.compile(
    r"^(?:s[iì]+|ok(?:ay|ei)?|certo|esatto|va bene|vabbene|d'accordo|perfetto|dai|vai|volentieri|confermo|conferma|procedi|fallo|falla|fai pure|approvo|approva(?:to|ta)?)"
    r"(?:[\s,]+(?:grazie|pure|s[iì]|confermo|conferma|procedi|fallo|falla|dai|vai|certo|va bene|perfetto|per favore|perfavore|approva|approvo))*[\s.!]*$",
    re.IGNORECASE,
)
_RX_NO = re.compile(
    r"^(?:no+|annulla|lascia (?:stare|perdere)|non farlo|ferma(?:ti)?|niente|rifiuta|rifiuto|non (?:adesso|ora)|meglio di no)(?:[\s,]+(?:grazie|per ora|lascia stare|lascia perdere|non farlo))*[\s.!]*$",
    re.IGNORECASE,
)


def e_conferma(messaggio: str) -> bool:
    return bool(_RX_SI.match((messaggio or "").strip()))


def e_rifiuto(messaggio: str) -> bool:
    return bool(_RX_NO.match((messaggio or "").strip()))
