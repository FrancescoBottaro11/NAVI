"""Ricordi di Navi (come `toof_ricordi`): nascono solo da una richiesta esplicita e si possono sempre rileggere e cancellare.

I dati tecnici non diventano ricordi: quelli stanno nelle misure. Qui vanno preferenze e fatti che le misure non dicono
(«la Libeccio va in bacino a marzo», «chiamami Enrico», «preferisco i costi in euro»)."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app import models, tempo
from app.errors import errore_http
from app.motore import turno

MAX_TESTO = 400
CHIAVE_NOME = "nome_utente"


def elenco(db: Session, user_id: str, nave_id: str | None = None) -> list[models.Ricordo]:
    q = db.query(models.Ricordo).filter(models.Ricordo.user_id == user_id)
    if nave_id is not None:
        q = q.filter(models.Ricordo.nave_id == nave_id)
    return q.order_by(models.Ricordo.creato_il.desc()).all()


def crea(db: Session, user_id: str, testo: str, *, nave_id: str | None = None, chiave: str | None = None) -> tuple[models.Ricordo, bool]:
    """Restituisce (ricordo, nuovo). Lo stesso testo non si salva due volte; una chiave (il nome) si aggiorna."""
    testo = " ".join((testo or "").split())[:MAX_TESTO]
    if not testo:
        raise errore_http(422, "vuoto", "Non c'è niente da ricordare.")
    for r in elenco(db, user_id):
        if r.testo.casefold() == testo.casefold() and r.nave_id == nave_id:
            return r, False
        if chiave and r.chiave == chiave:
            db.delete(r)
    r = models.Ricordo(id=f"ric_{uuid.uuid4().hex[:12]}", user_id=user_id, nave_id=nave_id, chiave=chiave, testo=testo, creato_il=tempo.ora_utc())
    db.add(r)
    turno.salva(db)
    return r, True


def elimina(db: Session, ricordo_id: str, user_id: str) -> None:
    r = db.get(models.Ricordo, ricordo_id or "")
    if r is None or r.user_id != user_id:
        raise errore_http(404, "non_trovato", "Questo ricordo non c'è più.")
    db.delete(r)
    turno.salva(db)


def per_il_contesto(db: Session, user_id: str) -> list[dict]:
    navi = {n.id: n.nome for n in db.query(models.Nave).all()}
    return [{"id": r.id, "testo": r.testo, "nave": navi.get(r.nave_id or "")} for r in elenco(db, user_id)[:30]]


def nome_utente(db: Session, user_id: str) -> str:
    u = db.get(models.Utente, user_id)
    return u.nome if u else ""
