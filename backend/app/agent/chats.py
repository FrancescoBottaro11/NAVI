"""Chats and the conversation turn (as in Toof's `chats.py`): one turn at a time per chat, one transaction per turn, and the same
idempotency key never produces two answers."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import clock, models
from app.agent import actions, ledger, loop, response, trace, turn
from app.agent import context as context_svc
from app.agent import state as state_svc
from app.agent.llm import get_llm
from app.errors import ModelError, http_error

logger = logging.getLogger(__name__)

WINDOW = 12  # latest messages passed to the model
MAIN_TITLE = "NAVI"
NEW_TITLE = "New chat"

TURN_RUNNING = "I am still working on your previous request: wait for the answer and then try again."
CHAT_CLEARED = "You cleared the chat while I was working: I saved and did nothing."


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def local_user(db: Session) -> models.User:
    """Locally there is a single person, without a password: the server only listens on this computer."""
    u = db.get(models.User, models.LOCAL_USER)
    if u is None:
        u = models.User(id=models.LOCAL_USER, name="", created_at=clock.now_utc())
        db.add(u)
        db.commit()
    return u


# ----------------------------------------------------------------------------------------------------------------- reading


def message_dict(m: models.Message) -> dict:
    return {
        "id": m.id, "role": m.role, "text": m.text, "created_at": m.created_at.isoformat(), "sources": m.sources or [], "cards": m.cards or [],
        "actions": [dict(a) for a in (m.actions or [])], "followups": m.followups or [], "attachments": m.attachments or [], "from_page": m.from_page, "outcomes": [],
    }


def _enrich(db: Session, messages: list[dict]) -> list[dict]:
    """Action statuses are today's, not those from when the message was written."""
    ids = [a["action_id"] for m in messages for a in m["actions"] if a.get("action_id")]
    rows = actions.rows_by_id(db, ids)
    outcomes = response.outcomes_for_messages(db, [m["id"] for m in messages if m["role"] == "navi"])
    for m in messages:
        m["actions"] = [actions.card(rows[a["action_id"]]) if a.get("action_id") in rows else a for a in m["actions"]]
        m["outcomes"] = outcomes.get(m["id"], [])
    return messages


def _overview(c: models.Chat) -> dict:
    last = c.messages[-1].text.strip() if c.messages else ""
    return {"id": c.id, "title": MAIN_TITLE if c.is_main else c.title, "is_main": c.is_main, "updated_at": c.updated_at.isoformat(),
            "preview": (last if len(last) <= 120 else last[:117] + "…") or None}


def main_chat(db: Session, user_id: str) -> models.Chat:
    c = db.scalars(select(models.Chat).where(models.Chat.user_id == user_id, models.Chat.is_main.is_(True))).first()
    if c is None:
        c = models.Chat(id=_id("chat"), title=MAIN_TITLE, is_main=True, user_id=user_id, updated_at=clock.now_utc(), state={})
        db.add(c)
        db.commit()
    return c


def _load(db: Session, chat_id: str, user_id: str) -> models.Chat:
    main_chat(db, user_id)
    c = db.scalars(
        select(models.Chat).where(models.Chat.id == chat_id, models.Chat.user_id == user_id).options(selectinload(models.Chat.messages))
        .execution_options(populate_existing=True)
    ).first()
    if c is None:
        raise http_error(404, "not_found", "This chat no longer exists.")
    return c


def all_of(db: Session, user_id: str) -> list[dict]:
    main_chat(db, user_id)
    rows = db.scalars(select(models.Chat).where(models.Chat.user_id == user_id).options(selectinload(models.Chat.messages))).all()
    first = [r for r in rows if r.is_main]
    others = sorted((r for r in rows if not r.is_main), key=lambda r: r.updated_at, reverse=True)
    return [_overview(r) for r in first + others]


def create(db: Session, user_id: str, title: str | None = None) -> dict:
    c = models.Chat(id=_id("chat"), title=(title or "").strip()[:120] or NEW_TITLE, is_main=False, user_id=user_id, updated_at=clock.now_utc(), state={})
    db.add(c)
    db.commit()
    return _overview(c)


def detail(db: Session, user_id: str, chat_id: str) -> dict:
    c = _load(db, chat_id, user_id)
    out = {**_overview(c), "messages": _enrich(db, [message_dict(m) for m in c.messages])}
    db.commit()  # any expiry noted while reading
    return out


def delete(db: Session, user_id: str, chat_id: str) -> None:
    c = _load(db, chat_id, user_id)
    if c.is_main:
        raise http_error(409, "main_chat", "The main chat cannot be deleted: you can clear it.")
    actions.close_pending_in_chat(db, c.id, user_id)
    db.delete(c)
    db.commit()


def clear(db: Session, user_id: str, chat_id: str) -> dict:
    c = _load(db, chat_id, user_id)
    actions.close_pending_in_chat(db, c.id, user_id)
    for m in list(c.messages):
        db.delete(m)
    state_svc.reset(c)
    c.clear_epoch = int(c.clear_epoch or 0) + 1  # a running turn notices and saves nothing
    c.updated_at = clock.now_utc()
    db.commit()
    return detail(db, user_id, chat_id)


# -------------------------------------------------------------------------------------------------------------------- turn

_RUNNING: set[str] = set()
_LOCK = threading.Lock()


@contextmanager
def _one_turn(chat_id: str):
    with _LOCK:
        if chat_id in _RUNNING:
            raise http_error(409, "turn_running", TURN_RUNNING)
        _RUNNING.add(chat_id)
    try:
        yield
    finally:
        with _LOCK:
            _RUNNING.discard(chat_id)


def _already_answered(db: Session, chat_id: str, key: str | None) -> dict | None:
    if not key:
        return None
    t = db.scalar(select(models.Turn).where(models.Turn.chat_id == chat_id, models.Turn.idempotency_key == key))
    m = db.get(models.Message, t.navi_message_id) if t is not None and t.navi_message_id else None
    return _enrich(db, [message_dict(m)])[0] if m is not None else None


def _history_entry(m: models.Message) -> dict:
    """A history message for the model, without cards: data are read again with tools."""
    return {"role": m.role, "text": m.text if len(m.text) <= 1500 else m.text[:1500] + "…"}


def _attachments(db: Session, chat_id: str, ids: list[str]) -> list[dict]:
    out = []
    for i in dict.fromkeys(ids or []):
        f = db.get(models.ImportedFile, i)
        if f is None or f.chat_id != chat_id:
            raise http_error(404, "attachment_not_found", "I can no longer find the attached file: upload it again.")
        out.append({"id": f.id, "file_name": f.file_name, "status": f.status, "summary": f.outcome})
    return out


def _write_turn(db: Session, *, turn_id: str, user_id: str, chat_id: str, started_at, start: float, tr: trace.Trace, key: str | None = None,
                user_message_id: str | None = None, navi_message_id: str | None = None, turn_actions=(), error: Exception | None = None) -> None:
    if error is None:
        outcome, detail_ = ("tool_failed" if any(s.get("outcome") == "error" for s in tr.tools) else "ok"), None
    elif isinstance(error, ModelError):
        outcome, detail_ = "provider", error.code
    else:
        outcome, detail_ = "error", type(error).__name__
    db.add(models.Turn(
        id=turn_id, chat_id=chat_id, user_id=user_id, user_message_id=user_message_id, navi_message_id=navi_message_id,
        started_at=started_at, duration_ms=int((time.monotonic() - start) * 1000), model=(tr.model or get_llm().name) if error is None else "",
        model_calls=tr.calls, input_tokens=tr.input_tokens, output_tokens=tr.output_tokens, tools=list(tr.tools),
        actions=[{"kind": a["kind"], "status": a["status"], "action_id": a["action_id"]} for a in turn_actions], outcome=outcome, error=detail_,
        idempotency_key=key if error is None else None,
    ))


def updated_actions(db: Session, user_id: str, chat_id: str, since) -> list[dict]:
    """The chat's actions decided from `since` on (also with a typed "yes"): the interface updates the cards already on screen."""
    A = models.Action
    rows = db.query(A).filter(A.chat_id == chat_id, A.user_id == user_id, A.decided_at.is_not(None), A.decided_at >= since, A.status != ledger.NOT_EXECUTED).order_by(A.decided_at).all()
    return [actions.card(r) for r in rows]


def send_message(db: Session, user_id: str, chat_id: str, text: str, *, attachment_ids: list[str] | None = None, key: str | None = None,
                 context: context_svc.PageContext | None = None, on_event=None) -> dict:
    c = _load(db, chat_id, user_id)
    key = (key or "").strip()[:128] or None
    if (done := _already_answered(db, c.id, key)) is not None:
        return done
    with _one_turn(c.id):
        return _turn(db, user_id, chat_id, text, attachment_ids or [], key, context, on_event)


def _turn(db: Session, user_id: str, chat_id: str, text: str, attachment_ids: list[str], key: str | None, context, on_event=None) -> dict:
    text = (text or "").strip()
    if not text and not attachment_ids:
        raise http_error(422, "empty", "Write something.")
    c = _load(db, chat_id, user_id)
    attachments = _attachments(db, c.id, attachment_ids)
    text = text or f"I am sending you the file {attachments[0]['file_name']}."
    page = context_svc.validate(db, context)
    now = clock.now_utc()
    earlier = list(c.messages)
    history = [_history_entry(m) for m in earlier[-WINDOW:]]
    position = (earlier[-1].position + 1) if earlier else 0
    user_message = models.Message(
        id=_id("msg"), chat_id=c.id, position=position, role="user", text=text, created_at=now, sources=[], cards=[], actions=[], followups=[],
        attachments=attachments or None, from_page=page.label if page else None,
    )
    db.add(user_message)
    if not c.is_main and c.title == NEW_TITLE and not earlier:
        c.title = text if len(text) <= 48 else text[:45] + "…"
    state = state_svc.read(c)
    version, epoch = int(c.state_version or 0), int(c.clear_epoch or 0)
    turn_id = ledger.new_turn_id()
    tr, token = trace.open_trace()
    start = time.monotonic()
    try:
        with turn.turn_transaction(turn_id):
            r = loop.answer(db, user_id=user_id, chat_id=c.id, message=text, history=history, state=state, attachments=attachments, context=page, on_event=on_event)
    except Exception as exc:
        db.rollback()
        try:
            _write_turn(db, turn_id=turn_id, user_id=user_id, chat_id=chat_id, started_at=now, start=start, tr=tr, error=exc)
            db.commit()
        except Exception:  # noqa: BLE001 - the trace must not hide the real error
            db.rollback()
        raise
    finally:
        trace.close_trace(token)
    epoch_now = db.execute(select(models.Chat.clear_epoch).where(models.Chat.id == c.id)).scalar()
    if int(epoch_now or 0) != epoch:
        db.rollback()
        raise http_error(409, "chat_cleared", CHAT_CLEARED)
    state_svc.save(db, c, state, version)
    created = max(clock.now_utc(), now)
    navi_message = models.Message(
        id=_id("msg"), chat_id=c.id, position=position + 1, role="navi", text=r.text, created_at=created, sources=r.sources, cards=r.cards,
        actions=r.actions, followups=r.followups,
    )
    db.add(navi_message)
    c.updated_at = created
    db.flush()
    ledger.assign_message(db, turn_id, navi_message.id)
    _write_turn(db, turn_id=turn_id, user_id=user_id, chat_id=c.id, started_at=now, start=start, tr=tr, key=key,
                user_message_id=user_message.id, navi_message_id=navi_message.id, turn_actions=r.actions)
    try:
        db.commit()
    except IntegrityError:  # two requests with the same key together: the first wins
        db.rollback()
        if (done := _already_answered(db, chat_id, key)) is not None:
            return done
        raise
    return _enrich(db, [message_dict(navi_message)])[0]
