"""La chat, le azioni da confermare e i ricordi."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models
from app.db import get_db
from app.motore import azioni, chats, registro, ricordi
from app.motore.contesto import ContestoPagina
from app.motore.strumenti import oggi

router = APIRouter()
UTENTE = models.UTENTE_LOCALE


class NuovaChat(BaseModel):
    titolo: str | None = Field(default=None, max_length=120)


class Messaggio(BaseModel):
    testo: str = Field(default="", max_length=4000)
    allegati: list[str] = Field(default_factory=list, max_length=5)
    chiave: str | None = Field(default=None, max_length=128)
    contesto: ContestoPagina | None = None


@router.get("/oggi")
def leggi_oggi(db: Session = Depends(get_db)):
    chats.principale(db, UTENTE)
    return oggi(db, UTENTE)


@router.get("/chat")
def elenco(db: Session = Depends(get_db)):
    chats.utente_locale(db)
    return chats.elenco(db, UTENTE)


@router.post("/chat")
def crea(d: NuovaChat, db: Session = Depends(get_db)):
    chats.utente_locale(db)
    return chats.crea(db, UTENTE, d.titolo)


@router.get("/chat/{chat_id}")
def leggi(chat_id: str, db: Session = Depends(get_db)):
    return chats.dettaglio(db, UTENTE, chat_id)


@router.delete("/chat/{chat_id}", status_code=204)
def elimina(chat_id: str, db: Session = Depends(get_db)):
    chats.elimina(db, UTENTE, chat_id)


@router.post("/chat/{chat_id}/svuota")
def svuota(chat_id: str, db: Session = Depends(get_db)):
    return chats.svuota(db, UTENTE, chat_id)


@router.post("/chat/{chat_id}/messaggi")
def manda(chat_id: str, d: Messaggio, db: Session = Depends(get_db)):
    chats.utente_locale(db)
    prima = registro_ora()
    r = chats.manda_messaggio(db, UTENTE, chat_id, d.testo, allegati_ids=d.allegati, chiave=d.chiave, contesto=d.contesto)
    return {"messaggio": r, "azioni_aggiornate": chats.azioni_aggiornate(db, UTENTE, chat_id, prima)}


def registro_ora():
    from app import tempo

    return tempo.ora_utc()


def _esito(db: Session, r: models.Azione) -> dict:
    db.commit()
    return azioni.scheda(r)


@router.post("/azioni/{azione_id}/conferma")
def conferma(azione_id: str, db: Session = Depends(get_db)):
    return _esito(db, azioni.conferma(db, azione_id, UTENTE))


@router.post("/azioni/{azione_id}/rifiuta")
def rifiuta(azione_id: str, db: Session = Depends(get_db)):
    return _esito(db, azioni.rifiuta(db, azione_id, UTENTE))


@router.post("/azioni/{azione_id}/annulla")
def annulla(azione_id: str, db: Session = Depends(get_db)):
    return _esito(db, azioni.annulla(db, azione_id, UTENTE))


@router.get("/azioni")
def storico(db: Session = Depends(get_db)):
    righe = db.query(models.Azione).filter(models.Azione.user_id == UTENTE, models.Azione.stato != registro.NON_ESEGUITA).order_by(models.Azione.creata_il.desc()).limit(60).all()
    return [{**azioni.scheda(r), "creata_il": r.creata_il.isoformat()} for r in righe]


@router.get("/ricordi")
def elenco_ricordi(db: Session = Depends(get_db)):
    return [{"id": r.id, "testo": r.testo} for r in ricordi.elenco(db, UTENTE)]


@router.delete("/ricordi/{ricordo_id}", status_code=204)
def elimina_ricordo(ricordo_id: str, db: Session = Depends(get_db)):
    ricordi.elimina(db, ricordo_id, UTENTE)
    db.commit()
