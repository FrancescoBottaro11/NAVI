"""NAVI's memories (as in `toof_ricordi`): created only on explicit request, always readable and deletable.

Technical data do not become memories: they live in the measurements. Here go preferences and facts the measurements do not
say ("Libeccio goes into dry dock in March", "call me Enrico", "I prefer costs in euros")."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app import clock, models
from app.agent import turn
from app.errors import http_error

MAX_TEXT = 400
NAME_KEY = "user_name"


def all_of(db: Session, user_id: str, vessel_id: str | None = None) -> list[models.Memory]:
    q = db.query(models.Memory).filter(models.Memory.user_id == user_id)
    if vessel_id is not None:
        q = q.filter(models.Memory.vessel_id == vessel_id)
    return q.order_by(models.Memory.created_at.desc()).all()


def create(db: Session, user_id: str, text: str, *, vessel_id: str | None = None, key: str | None = None) -> tuple[models.Memory, bool]:
    """Returns (memory, new). The same text is not saved twice; a key (the name) is updated."""
    text = " ".join((text or "").split())[:MAX_TEXT]
    if not text:
        raise http_error(422, "empty", "There is nothing to remember.")
    for r in all_of(db, user_id):
        if r.text.casefold() == text.casefold() and r.vessel_id == vessel_id:
            return r, False
        if key and r.key == key:
            db.delete(r)
    r = models.Memory(id=f"ric_{uuid.uuid4().hex[:12]}", user_id=user_id, vessel_id=vessel_id, key=key, text=text, created_at=clock.now_utc())
    db.add(r)
    turn.save(db)
    return r, True


def delete(db: Session, memory_id: str, user_id: str) -> None:
    r = db.get(models.Memory, memory_id or "")
    if r is None or r.user_id != user_id:
        raise http_error(404, "not_found", "This memory no longer exists.")
    db.delete(r)
    turn.save(db)


def for_context(db: Session, user_id: str) -> list[dict]:
    names = {v.id: v.name for v in db.query(models.Vessel).all()}
    return [{"id": r.id, "text": r.text, "vessel": names.get(r.vessel_id or "")} for r in all_of(db, user_id)[:30]]


def user_name(db: Session, user_id: str) -> str:
    u = db.get(models.User, user_id)
    return u.name if u else ""
