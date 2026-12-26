"""Chat, actions to confirm and memories."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import clock, models
from app.agent import actions, chats, ledger, memories
from app.agent.context import PageContext
from app.agent.tools import today
from app.db import get_db

router = APIRouter()
USER = models.LOCAL_USER


class NewChat(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class NewMessage(BaseModel):
    text: str = Field(default="", max_length=4000)
    attachments: list[str] = Field(default_factory=list, max_length=5)
    key: str | None = Field(default=None, max_length=128)
    context: PageContext | None = None


@router.get("/today")
def read_today(db: Session = Depends(get_db)):
    chats.main_chat(db, USER)
    return today(db, USER)


@router.get("/chats")
def list_chats(db: Session = Depends(get_db)):
    chats.local_user(db)
    return chats.all_of(db, USER)


@router.post("/chats")
def create(d: NewChat, db: Session = Depends(get_db)):
    chats.local_user(db)
    return chats.create(db, USER, d.title)


@router.get("/chats/{chat_id}")
def read(chat_id: str, db: Session = Depends(get_db)):
    return chats.detail(db, USER, chat_id)


@router.delete("/chats/{chat_id}", status_code=204)
def delete(chat_id: str, db: Session = Depends(get_db)):
    chats.delete(db, USER, chat_id)


@router.post("/chats/{chat_id}/clear")
def clear(chat_id: str, db: Session = Depends(get_db)):
    return chats.clear(db, USER, chat_id)


@router.post("/chats/{chat_id}/messages")
def send(chat_id: str, d: NewMessage, db: Session = Depends(get_db)):
    chats.local_user(db)
    since = clock.now_utc()
    r = chats.send_message(db, USER, chat_id, d.text, attachment_ids=d.attachments, key=d.key, context=d.context)
    return {"message": r, "updated_actions": chats.updated_actions(db, USER, chat_id, since)}


def _result(db: Session, r: models.Action) -> dict:
    db.commit()
    return actions.card(r)


@router.post("/actions/{action_id}/confirm")
def confirm(action_id: str, db: Session = Depends(get_db)):
    return _result(db, actions.confirm(db, action_id, USER))


@router.post("/actions/{action_id}/reject")
def reject(action_id: str, db: Session = Depends(get_db)):
    return _result(db, actions.reject(db, action_id, USER))


@router.post("/actions/{action_id}/undo")
def undo(action_id: str, db: Session = Depends(get_db)):
    return _result(db, actions.undo(db, action_id, USER))


@router.get("/actions")
def history(db: Session = Depends(get_db)):
    A = models.Action
    rows = db.query(A).filter(A.user_id == USER, A.status != ledger.NOT_EXECUTED).order_by(A.created_at.desc()).limit(60).all()
    return [actions.card(r) for r in rows]


@router.get("/memories")
def list_memories(db: Session = Depends(get_db)):
    return [{"id": r.id, "text": r.text} for r in memories.all_of(db, USER)]


@router.delete("/memories/{memory_id}", status_code=204)
def delete_memory(memory_id: str, db: Session = Depends(get_db)):
    memories.delete(db, memory_id, USER)
    db.commit()
