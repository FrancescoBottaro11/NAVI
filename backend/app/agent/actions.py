"""Action ledger, "Undo" and "Confirm" (as in `toof_azioni`).

The policy lives in ONE table, `action_types.TYPES`: for each kind it says whether it runs at once with "Undo" or needs a person's
"yes". The model never decides the policy. "Undo" and confirmation are valid for 24 hours.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from app import clock, models
from app.agent import ledger, turn
from app.errors import http_error, http_message

logger = logging.getLogger(__name__)

RUN_WITH_UNDO = "run_with_undo"
CONFIRM = "confirm"

UNDO_WINDOW = timedelta(hours=24)
CONFIRM_WINDOW = timedelta(hours=24)
MAX_RUNNING = timedelta(minutes=5)  # beyond this, a half-done execution becomes an error
RUNNING = "running"
BUTTON, TEXT, SYSTEM = "button", "text", "system"

DECIDED_STATES = ("confirmed", "rejected", "undone", "expired", "superseded", "error")


@dataclass(frozen=True)
class Violation:
    """A precondition that no longer holds at confirmation time."""

    code: str  # changed | not_found | duplicate | expired
    message: str


@dataclass(frozen=True)
class ActionType:
    policy: str
    title: str  # card header in chat
    areas: tuple[str, ...]  # what refreshes in the interface when it happens
    # CONFIRM: really executes and returns the outcome text
    run: Callable[[Session, models.Action], str] | None = None
    # RUN_WITH_UNDO: removes what had been done
    undo: Callable[[Session, models.Action], None] | None = None
    undone: str = "Undone: everything is as before."
    preconditions: tuple[Callable[[Session, models.Action], Violation | None], ...] = ()
    # A new proposal on the same object takes the place of the old one
    supersedable: bool = False


def type_of(row: models.Action) -> ActionType | None:
    from app.agent.action_types import TYPES

    return TYPES.get(row.kind)


def policy(kind: str) -> str | None:
    from app.agent.action_types import TYPES

    t = TYPES.get(kind)
    return t.policy if t else None


def _row(db: Session, *, user_id: str, chat_id: str, kind: str, status: str, label: str, ref_type: str, ref_id: str, params: dict,
         vessel_id: str | None, details: list[dict] | None, key: str | None, lifetime: timedelta, detail: str | None = None) -> models.Action:
    now = clock.now_utc()
    row = models.Action(
        id=f"az_{uuid.uuid4().hex[:12]}", chat_id=chat_id, user_id=user_id, turn_id=turn.current_turn(), kind=kind, params=params, status=status,
        ref_type=ref_type, ref_id=ref_id, vessel_id=vessel_id, label=label[:300], details=details or [], created_at=now,
        expires_at=now + lifetime, operation_key=key, result_detail=ledger.truncate(detail), result_code="ok" if status == "executed" else None,
    )
    db.add(row)
    db.flush()
    return row


def record_executed(db: Session, *, user_id: str, chat_id: str, kind: str, label: str, ref_type: str, ref_id: str, params: dict | None = None,
                    vessel_id: str | None = None, details: list[dict] | None = None, key: str | None = None, detail: str | None = None) -> models.Action:
    """The row of an action already done, which can be undone."""
    return _row(db, user_id=user_id, chat_id=chat_id, kind=kind, status="executed", label=label, ref_type=ref_type, ref_id=ref_id,
                params=params or {}, vessel_id=vessel_id, details=details, key=key, lifetime=UNDO_WINDOW, detail=detail)


def propose_or_reuse(db: Session, *, user_id: str, chat_id: str, kind: str, label: str, ref_type: str, ref_id: str, params: dict,
                     vessel_id: str | None = None, details: list[dict] | None = None, key: str | None = None) -> tuple[models.Action, bool]:
    """The only way to create a proposal. An identical pending one is reused; if a different one exists on the same object, the
    old one becomes `superseded` and can no longer be confirmed. Returns (row, was already there)."""
    from app.agent.action_types import TYPES

    waiting = pending_in_chat(db, chat_id, user_id)
    for r in waiting:
        if r.kind == kind and (r.ref_id or "") == (ref_id or "") and r.params == params:
            return r, True
    new = _row(db, user_id=user_id, chat_id=chat_id, kind=kind, status="pending", label=label, ref_type=ref_type, ref_id=ref_id,
               params=params, vessel_id=vessel_id, details=details, key=key, lifetime=CONFIRM_WINDOW)
    if TYPES[kind].supersedable and ref_id:
        for r in waiting:
            if r.kind == kind and r.ref_type == ref_type and r.ref_id == ref_id:
                db.execute(
                    update(models.Action).where(models.Action.id == r.id, models.Action.status == "pending")
                    .values(status="superseded", decided_at=clock.now_utc(), decided_by=SYSTEM, result_code="superseded",
                            result_detail="Replaced by a more recent proposal.", superseded_by=new.id)
                )
                db.refresh(r)
    return new, False


# ----------------------------------------------------------------------------------------------------------------- reading


def _expired(row: models.Action) -> bool:
    return row.expires_at is not None and row.expires_at < clock.now_utc()


def _refresh_expiry(row: models.Action) -> None:
    if row.status == "pending" and _expired(row):
        row.status, row.decided_at, row.result_code, row.decided_by = "expired", clock.now_utc(), "expired", SYSTEM
        row.result_detail = "24 hours passed without an answer: if you still need it, ask me again."
    elif row.status == RUNNING and row.decided_at is not None and row.decided_at + MAX_RUNNING < clock.now_utc():
        row.status, row.result_code, row.decided_by = "error", "error", SYSTEM
        row.result_detail = "Execution was interrupted."


def load(db: Session, action_id: str, user_id: str) -> models.Action:
    row = db.get(models.Action, action_id or "")
    if row is None or row.user_id != user_id:
        raise http_error(404, "not_found", "Action not found.")
    _refresh_expiry(row)
    return row


def _pending(db: Session, *filters) -> list[models.Action]:
    A = models.Action
    rows = db.query(A).filter(*filters, A.status == "pending").order_by(A.created_at).all()
    for r in rows:
        _refresh_expiry(r)
    return [r for r in rows if r.status == "pending"]


def pending_in_chat(db: Session, chat_id: str, user_id: str) -> list[models.Action]:
    return _pending(db, models.Action.chat_id == chat_id, models.Action.user_id == user_id)


def all_pending(db: Session, user_id: str) -> list[models.Action]:
    """Proposals still to be decided in all chats: for the "Today" summary."""
    return _pending(db, models.Action.user_id == user_id)


def shown_in_last_message(db: Session, chat_id: str) -> set[str]:
    M = models.Message
    last = db.query(M).filter(M.chat_id == chat_id, M.role == "navi").order_by(M.created_at.desc(), M.position.desc()).first()
    return {a["action_id"] for a in ((last.actions if last else None) or []) if isinstance(a, dict) and a.get("action_id")}


def open_proposals(db: Session, chat_id: str, user_id: str) -> list[models.Action]:
    """Proposals a typed "yes" or "no" can decide: pending and shown in NAVI's last message. The others are decided only with
    the button."""
    shown = shown_in_last_message(db, chat_id)
    return [r for r in pending_in_chat(db, chat_id, user_id) if r.id in shown]


def recent_in_chat(db: Session, chat_id: str, user_id: str, limit: int = 8) -> list[dict]:
    """The chat's latest actions with their outcome, for the model's context: also those decided with the button, which leave no
    messages in chat."""
    A = models.Action
    rows = db.query(A).filter(A.chat_id == chat_id, A.user_id == user_id, A.status.in_(("executed", *DECIDED_STATES))).order_by(A.created_at.desc()).limit(limit).all()
    return [{"action_id": r.id, "kind": r.kind, "description": r.label, "status": r.status, "outcome": r.result_detail, "vessel_id": r.vessel_id,
             "ref_id": r.ref_id, "undoable": undoable(r)} for r in rows]


def rows_by_id(db: Session, ids: list[str]) -> dict[str, models.Action]:
    if not ids:
        return {}
    rows = db.query(models.Action).filter(models.Action.id.in_(ids)).all()
    for r in rows:
        _refresh_expiry(r)
    return {r.id: r for r in rows}


def undoable(row: models.Action) -> bool:
    return row.status == "executed" and policy(row.kind) == RUN_WITH_UNDO and not _expired(row)


def card(row: models.Action) -> dict:
    """The action as the interface sees it, always with its current status."""
    t = type_of(row)
    return {
        "action_id": row.id, "kind": row.kind, "title": t.title if t else row.kind, "label": row.label, "details": row.details or [],
        "status": row.status, "undoable": undoable(row), "outcome": row.result_detail, "vessel_id": row.vessel_id, "ref_type": row.ref_type,
        "ref_id": row.ref_id, "areas": list(t.areas) if t else [], "created_at": row.created_at.isoformat(),
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
    }


# --------------------------------------------------------------------------------------------------------------- decisions


def _transition(db: Session, row: models.Action, from_: str, to: str, *, decided_by: str, code: str | None = None, detail: str | None = None) -> bool:
    """Conditional status change (`UPDATE … WHERE status = from`): true only for whoever really changes it."""
    values: dict = {"status": to, "decided_at": clock.now_utc(), "decided_by": decided_by}
    if code:
        values["result_code"] = code
    if detail:
        values["result_detail"] = ledger.truncate(detail)
    touched = db.execute(update(models.Action).where(models.Action.id == row.id, models.Action.status == from_).values(**values)).rowcount
    if touched:
        turn.save(db)
    db.refresh(row)
    return bool(touched)


def confirm(db: Session, action_id: str, user_id: str, decided_by: str = BUTTON) -> models.Action:
    """Really execute what was waiting. First check again on current data that the proposal still holds."""
    row = load(db, action_id, user_id)
    if row.status == "expired":
        turn.save(db)
        raise http_error(409, "expired", row.result_detail or "The proposal has expired: ask me again.")
    if row.status == "superseded":
        raise http_error(409, "superseded", "There is a more recent proposal on this: use that one.")
    if row.status == RUNNING:
        return row  # another request is already executing it: no second execution
    if row.status != "pending":
        raise http_error(409, "already_decided", "This proposal has already been decided.")
    t = type_of(row)
    if t is None or t.run is None:
        raise http_error(409, "not_confirmable", "This action cannot be confirmed.")
    for check in t.preconditions:
        v = check(db, row)
        if v is not None:
            _transition(db, row, "pending", "expired" if v.code == "expired" else "error", decided_by=decided_by, code=v.code, detail=v.message)
            raise http_error(404 if v.code == "not_found" else 409, v.code, v.message)
    if not _transition(db, row, "pending", RUNNING, decided_by=decided_by):
        if row.status == RUNNING:
            return row
        raise http_error(409, "already_decided", "This proposal has already been decided.")
    try:
        with turn.turn_transaction(), turn.savepoint(db):  # if it fails only this is undone, not the current turn
            text = t.run(db, row)
    except Exception as exc:  # noqa: BLE001 - the outcome stays in the ledger
        http_status = getattr(exc, "status_code", None)
        row.status = "error"
        row.decided_at, row.decided_by = clock.now_utc(), decided_by
        row.result_code = {404: "not_found", 409: "changed", 422: "invalid"}.get(http_status, "error")
        row.result_detail = ledger.truncate(http_message(exc) or "I could not do it: nothing was changed.")
        turn.save(db)
        if http_status is None:
            logger.exception("Confirmation of %s failed", row.kind)
            raise http_error(409, "error", row.result_detail) from exc
        raise
    row.status, row.result_code, row.result_detail = "confirmed", "ok", ledger.truncate(text)
    row.decided_at, row.decided_by = clock.now_utc(), decided_by
    turn.save(db)
    return row


REJECTED_TEXT = "All right, I will not do anything."


def reject(db: Session, action_id: str, user_id: str, decided_by: str = BUTTON) -> models.Action:
    row = load(db, action_id, user_id)
    if row.status != "pending" or not _transition(db, row, "pending", "rejected", decided_by=decided_by, detail=REJECTED_TEXT):
        raise http_error(409, "already_decided", "This proposal has already been decided.")
    return row


def undo(db: Session, action_id: str, user_id: str, decided_by: str = BUTTON) -> models.Action:
    """Remove what NAVI had done, as long as it is possible."""
    row = load(db, action_id, user_id)
    t = type_of(row)
    if row.status == "undone":
        raise http_error(409, "already_undone", "It has already been undone.")
    if row.status != "executed" or t is None or t.undo is None:
        raise http_error(409, "not_undoable", "This action cannot be undone.")
    if _expired(row):
        raise http_error(409, "expired", "More than 24 hours have passed: I can no longer undo it.")
    with turn.turn_transaction(), turn.savepoint(db):
        t.undo(db, row)
    row.status, row.result_code, row.result_detail = "undone", "ok", t.undone
    row.decided_at, row.decided_by = clock.now_utc(), decided_by
    turn.save(db)
    return row


def close_pending_in_chat(db: Session, chat_id: str, user_id: str) -> None:
    """Clearing or deleting a chat closes its proposals: a later "yes" executes nothing."""
    for r in pending_in_chat(db, chat_id, user_id):
        db.execute(
            update(models.Action).where(models.Action.id == r.id, models.Action.status == "pending")
            .values(status="rejected", decided_at=clock.now_utc(), decided_by=SYSTEM, result_detail="Closed together with the chat.")
        )
        db.refresh(r)


# ---------------------------------------------------------------------------------------------------- "yes" and "no" in words

_YES_WORD = r"(?:yes|yeah|yep|ok(?:ay)?|sure|confirm(?:ed)?|proceed|go ahead|do it|approved?|agreed|fine|correct|of course|sounds good)"
_YES = re.compile(rf"^{_YES_WORD}(?:[\s,]+(?:{_YES_WORD}|please|thanks|thank you|then))*[\s.!]*$", re.IGNORECASE)
_NO_WORD = r"(?:no|nope|cancel|never ?mind|reject|stop|don['’]?t|do not|not now|leave it)"
_NO = re.compile(rf"^{_NO_WORD}(?:[\s,]+(?:{_NO_WORD}|please|thanks|thank you|do it|for now))*[\s.!]*$", re.IGNORECASE)


def is_confirmation(message: str) -> bool:
    return bool(_YES.match((message or "").strip()))


def is_rejection(message: str) -> bool:
    return bool(_NO.match((message or "").strip()))
