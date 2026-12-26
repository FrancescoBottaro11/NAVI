"""Le chat e il turno di conversazione (come `chats.py` di Toof): un solo turno alla volta per chat, una sola transazione per turno, e la
stessa chiave di idempotenza non produce mai due risposte."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import models, tempo
from app.errors import ErroreModello, errore_http
from app.motore import agente, azioni, contesto as contesto_svc, registro, risposta as risposta_svc, stato as stato_svc, traccia, turno
from app.motore.llm import get_llm

logger = logging.getLogger(__name__)

FINESTRA = 12  # ultimi messaggi passati al modello
TITOLO_PRINCIPALE = "Navi"
TITOLO_NUOVA = "Nuova chat"

MSG_TURNO_IN_CORSO = "Sto ancora lavorando alla tua richiesta di prima: aspetta la risposta e poi riprova."
MSG_CHAT_SVUOTATA = "Hai svuotato la chat mentre lavoravo: non ho salvato né fatto nulla."


def _id(prefisso: str) -> str:
    return f"{prefisso}_{uuid.uuid4().hex[:12]}"


def utente_locale(db: Session) -> models.Utente:
    """In locale c'è una persona sola, senza password: il server ascolta soltanto su questo computer."""
    u = db.get(models.Utente, models.UTENTE_LOCALE)
    if u is None:
        u = models.Utente(id=models.UTENTE_LOCALE, nome="", creato_il=tempo.ora_utc())
        db.add(u)
        db.commit()
    return u


# ------------------------------------------------------------------------------------------------------------------ lettura


def messaggio_dict(m: models.Messaggio) -> dict:
    return {
        "id": m.id, "ruolo": m.ruolo, "testo": m.testo, "creato_il": m.creato_il.isoformat(), "fonti": m.fonti or [], "schede": m.schede or [],
        "azioni": [dict(a) for a in (m.azioni or [])], "seguiti": m.seguiti or [], "allegati": m.allegati or [], "da": m.da, "esiti": [],
    }


def _arricchisci(db: Session, messaggi: list[dict]) -> list[dict]:
    """Lo stato delle azioni è quello di adesso, non quello di quando è stato scritto il messaggio."""
    ids = [a["azione_id"] for m in messaggi for a in m["azioni"] if a.get("azione_id")]
    righe = azioni.stato_azioni(db, ids)
    esiti = risposta_svc.esiti_per_messaggi(db, [m["id"] for m in messaggi if m["ruolo"] == "navi"])
    for m in messaggi:
        m["azioni"] = [azioni.scheda(righe[a["azione_id"]]) if a.get("azione_id") in righe else a for a in m["azioni"]]
        m["esiti"] = esiti.get(m["id"], [])
    return messaggi


def _riepilogo(c: models.Chat) -> dict:
    ultimo = c.messaggi[-1].testo.strip() if c.messaggi else ""
    return {
        "id": c.id, "titolo": TITOLO_PRINCIPALE if c.principale else c.titolo, "principale": c.principale,
        "aggiornata_il": c.aggiornata_il.isoformat(), "anteprima": (ultimo if len(ultimo) <= 120 else ultimo[:117] + "…") or None,
    }


def principale(db: Session, user_id: str) -> models.Chat:
    c = db.scalars(select(models.Chat).where(models.Chat.user_id == user_id, models.Chat.principale.is_(True))).first()
    if c is None:
        c = models.Chat(id=_id("chat"), titolo=TITOLO_PRINCIPALE, principale=True, user_id=user_id, aggiornata_il=tempo.ora_utc(), stato={})
        db.add(c)
        db.commit()
    return c


def _carica(db: Session, chat_id: str, user_id: str) -> models.Chat:
    principale(db, user_id)
    c = db.scalars(
        select(models.Chat).where(models.Chat.id == chat_id, models.Chat.user_id == user_id).options(selectinload(models.Chat.messaggi))
        .execution_options(populate_existing=True)
    ).first()
    if c is None:
        raise errore_http(404, "non_trovata", "Questa chat non c'è più.")
    return c


def elenco(db: Session, user_id: str) -> list[dict]:
    principale(db, user_id)
    righe = db.scalars(select(models.Chat).where(models.Chat.user_id == user_id).options(selectinload(models.Chat.messaggi))).all()
    prime = [r for r in righe if r.principale]
    altre = sorted((r for r in righe if not r.principale), key=lambda r: r.aggiornata_il, reverse=True)
    return [_riepilogo(r) for r in prime + altre]


def crea(db: Session, user_id: str, titolo: str | None = None) -> dict:
    c = models.Chat(id=_id("chat"), titolo=(titolo or "").strip()[:120] or TITOLO_NUOVA, principale=False, user_id=user_id, aggiornata_il=tempo.ora_utc(), stato={})
    db.add(c)
    db.commit()
    return _riepilogo(c)


def dettaglio(db: Session, user_id: str, chat_id: str) -> dict:
    c = _carica(db, chat_id, user_id)
    out = {**_riepilogo(c), "messaggi": _arricchisci(db, [messaggio_dict(m) for m in c.messaggi])}
    db.commit()  # eventuali scadenze segnate in lettura
    return out


def elimina(db: Session, user_id: str, chat_id: str) -> None:
    c = _carica(db, chat_id, user_id)
    if c.principale:
        raise errore_http(409, "principale", "La chat principale non si elimina: puoi svuotarla.")
    azioni.chiudi_in_attesa_della_chat(db, c.id, user_id)
    db.delete(c)
    db.commit()


def svuota(db: Session, user_id: str, chat_id: str) -> dict:
    c = _carica(db, chat_id, user_id)
    azioni.chiudi_in_attesa_della_chat(db, c.id, user_id)
    for m in list(c.messaggi):
        db.delete(m)
    stato_svc.azzera(c)
    c.epoca_pulizia = int(c.epoca_pulizia or 0) + 1  # un turno in corso se ne accorge e non salva nulla
    c.aggiornata_il = tempo.ora_utc()
    db.commit()
    return dettaglio(db, user_id, chat_id)


# -------------------------------------------------------------------------------------------------------------------- turno

_IN_CORSO: set[str] = set()
_BLOCCO = threading.Lock()


@contextmanager
def _un_solo_turno(chat_id: str):
    with _BLOCCO:
        if chat_id in _IN_CORSO:
            raise errore_http(409, "turno_in_corso", MSG_TURNO_IN_CORSO)
        _IN_CORSO.add(chat_id)
    try:
        yield
    finally:
        with _BLOCCO:
            _IN_CORSO.discard(chat_id)


def _gia_risposto(db: Session, chat_id: str, chiave: str | None) -> dict | None:
    if not chiave:
        return None
    t = db.scalar(select(models.Turno).where(models.Turno.chat_id == chat_id, models.Turno.chiave_idempotenza == chiave))
    m = db.get(models.Messaggio, t.messaggio_navi_id) if t is not None and t.messaggio_navi_id else None
    return _arricchisci(db, [messaggio_dict(m)])[0] if m is not None else None


def _voce(m: models.Messaggio) -> dict:
    """Un messaggio della cronologia per il modello, senza le schede: i dati si rileggono con gli strumenti."""
    return {"ruolo": m.ruolo, "testo": m.testo if len(m.testo) <= 1500 else m.testo[:1500] + "…"}


def _allegati(db: Session, chat_id: str, ids: list[str]) -> list[dict]:
    out = []
    for i in dict.fromkeys(ids or []):
        f = db.get(models.FileImportato, i)
        if f is None or f.chat_id != chat_id:
            raise errore_http(404, "allegato_non_trovato", "Non trovo più il file allegato: ricaricalo.")
        out.append({"id": f.id, "nome_file": f.nome_file, "stato": f.stato, "riassunto": f.esito})
    return out


def _scrivi_turno(db: Session, *, turno_id: str, user_id: str, chat_id: str, iniziato_il, inizio: float, tr: traccia.Traccia, chiave: str | None = None,
                  messaggio_utente_id: str | None = None, messaggio_navi_id: str | None = None, azioni_turno=(), errore: Exception | None = None) -> None:
    if errore is None:
        esito, dettaglio_errore = ("strumento_fallito" if any(s.get("esito") == "errore" for s in tr.strumenti) else "ok"), None
    elif isinstance(errore, ErroreModello):
        esito, dettaglio_errore = "fornitore", errore.codice
    else:
        esito, dettaglio_errore = "errore", type(errore).__name__
    db.add(models.Turno(
        id=turno_id, chat_id=chat_id, user_id=user_id, messaggio_utente_id=messaggio_utente_id, messaggio_navi_id=messaggio_navi_id,
        iniziato_il=iniziato_il, durata_ms=int((time.monotonic() - inizio) * 1000), modello=get_llm().nome if errore is None else "",
        chiamate_modello=tr.chiamate, token_input=tr.token_input, token_output=tr.token_output, strumenti=list(tr.strumenti),
        azioni=[{"tipo": a["tipo"], "stato": a["stato"], "azione_id": a["azione_id"]} for a in azioni_turno], esito=esito, errore=dettaglio_errore,
        chiave_idempotenza=chiave if errore is None else None,
    ))


def azioni_aggiornate(db: Session, user_id: str, chat_id: str, dal) -> list[dict]:
    """Le azioni della chat decise da `dal` in poi (anche con un «sì» scritto): l'interfaccia aggiorna le schede già sullo schermo."""
    righe = (
        db.query(models.Azione)
        .filter(models.Azione.chat_id == chat_id, models.Azione.user_id == user_id, models.Azione.decisa_il.is_not(None), models.Azione.decisa_il >= dal,
                models.Azione.stato != registro.NON_ESEGUITA)
        .order_by(models.Azione.decisa_il).all()
    )
    return [azioni.scheda(r) for r in righe]


def manda_messaggio(
    db: Session, user_id: str, chat_id: str, testo: str, *, allegati_ids: list[str] | None = None, chiave: str | None = None,
    contesto: contesto_svc.ContestoPagina | None = None,
) -> dict:
    c = _carica(db, chat_id, user_id)
    chiave = (chiave or "").strip()[:128] or None
    if (gia := _gia_risposto(db, c.id, chiave)) is not None:
        return gia
    with _un_solo_turno(c.id):
        return _turno(db, user_id, chat_id, testo, allegati_ids or [], chiave, contesto)


def _turno(db: Session, user_id: str, chat_id: str, testo: str, allegati_ids: list[str], chiave: str | None, contesto) -> dict:
    testo = (testo or "").strip()
    if not testo and not allegati_ids:
        raise errore_http(422, "vuoto", "Scrivi qualcosa.")
    c = _carica(db, chat_id, user_id)
    allegati = _allegati(db, c.id, allegati_ids)
    testo = testo or f"Ti mando il file {allegati[0]['nome_file']}."
    pagina = contesto_svc.valida(db, contesto)
    ora = tempo.ora_utc()
    prima = list(c.messaggi)
    history = [_voce(m) for m in prima[-FINESTRA:]]
    posizione = (prima[-1].posizione + 1) if prima else 0
    msg_utente = models.Messaggio(
        id=_id("msg"), chat_id=c.id, posizione=posizione, ruolo="utente", testo=testo, creato_il=ora, fonti=[], schede=[], azioni=[], seguiti=[],
        allegati=allegati or None, da=pagina.etichetta if pagina else None,
    )
    db.add(msg_utente)
    if not c.principale and c.titolo == TITOLO_NUOVA and not prima:
        c.titolo = testo if len(testo) <= 48 else testo[:45] + "…"
    stato = stato_svc.leggi(c)
    versione, epoca = int(c.stato_versione or 0), int(c.epoca_pulizia or 0)
    turno_id = registro.nuovo_turno_id()
    tr, token = traccia.apri()
    inizio = time.monotonic()
    try:
        with turno.transazione_turno(turno_id):
            r = agente.rispondi(db, user_id=user_id, chat_id=c.id, messaggio=testo, history=history, stato=stato, allegati=allegati, contesto=pagina)
    except Exception as exc:
        db.rollback()
        try:
            _scrivi_turno(db, turno_id=turno_id, user_id=user_id, chat_id=chat_id, iniziato_il=ora, inizio=inizio, tr=tr, errore=exc)
            db.commit()
        except Exception:  # noqa: BLE001 - la traccia non deve coprire l'errore vero
            db.rollback()
        raise
    finally:
        traccia.chiudi(token)
    epoca_ora = db.execute(select(models.Chat.epoca_pulizia).where(models.Chat.id == c.id)).scalar()
    if int(epoca_ora or 0) != epoca:
        db.rollback()
        raise errore_http(409, "chat_svuotata", MSG_CHAT_SVUOTATA)
    stato_svc.salva(db, c, stato, versione)
    creato = max(tempo.ora_utc(), ora)
    msg_navi = models.Messaggio(
        id=_id("msg"), chat_id=c.id, posizione=posizione + 1, ruolo="navi", testo=r.testo, creato_il=creato, fonti=r.fonti, schede=r.schede,
        azioni=r.azioni, seguiti=r.seguiti,
    )
    db.add(msg_navi)
    c.aggiornata_il = creato
    db.flush()
    registro.assegna_messaggio(db, turno_id, msg_navi.id)
    _scrivi_turno(db, turno_id=turno_id, user_id=user_id, chat_id=c.id, iniziato_il=ora, inizio=inizio, tr=tr, chiave=chiave,
                  messaggio_utente_id=msg_utente.id, messaggio_navi_id=msg_navi.id, azioni_turno=r.azioni)
    try:
        db.commit()
    except IntegrityError:  # due richieste con la stessa chiave insieme: vince la prima
        db.rollback()
        if (gia := _gia_risposto(db, chat_id, chiave)) is not None:
            return gia
        raise
    return _arricchisci(db, [messaggio_dict(msg_navi)])[0]
