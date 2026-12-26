"""Conversation state (as in `toof_stato`). ONLY the server writes it: the vessel under discussion, the things just touched and
what the local brain must remember at the next message. Never technical values: those are always read again from the database."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from app import clock, models

logger = logging.getLogger(__name__)

MAX_ENTITIES = 10
LIFETIME = timedelta(hours=24)


def empty() -> dict:
    return {"vessel": None, "entities": [], "brain": None, "updated_at": None}


def _fresh(when: str | None) -> bool:
    try:
        return when is not None and datetime.fromisoformat(when) >= clock.now_utc() - LIFETIME
    except ValueError:
        return False


def read(chat: models.Chat) -> dict:
    """A copy of the saved state. Anything older than 24 hours no longer counts: better to ask than act on the wrong vessel."""
    raw = chat.state if isinstance(chat.state, dict) else {}
    state = empty()
    if not _fresh(raw.get("updated_at")):
        return state
    vessel = raw.get("vessel")
    if isinstance(vessel, dict) and vessel.get("id"):
        state["vessel"] = {"id": vessel["id"], "name": vessel.get("name", "")}
    state["entities"] = [e for e in (raw.get("entities") or []) if isinstance(e, dict) and e.get("type") and e.get("id")][-MAX_ENTITIES:]
    state["brain"] = raw.get("brain") if isinstance(raw.get("brain"), dict) else None
    state["updated_at"] = raw.get("updated_at")
    return state


def set_vessel(state: dict, vessel_id: str, name: str) -> None:
    state["vessel"] = {"id": vessel_id, "name": name}


def add_entity(state: dict, kind: str, id_: str, label: str) -> None:
    """Something just created or mentioned ("the intervention on the cooler"), to understand "move it" or "delete it"."""
    entries = [e for e in state.get("entities") or [] if not (e["type"] == kind and e["id"] == id_)]
    entries.append({"type": kind, "id": id_, "label": label[:160]})
    state["entities"] = entries[-MAX_ENTITIES:]


def save(db: Session, chat: models.Chat, state: dict, version_read: int) -> bool:
    """Conditional write: if the state changed meanwhile ("Clear chat") it is not overwritten."""
    document = {**state, "updated_at": clock.now_utc().isoformat()}
    result = db.execute(update(models.Chat).where(models.Chat.id == chat.id, models.Chat.state_version == version_read).values(state=document, state_version=version_read + 1))
    if result.rowcount != 1:
        logger.warning("State of chat %s not saved: it changed during the turn", chat.id)
        return False
    db.refresh(chat, ["state", "state_version"])
    return True


def reset(chat: models.Chat) -> None:
    chat.state = empty()
    chat.state_version = int(chat.state_version or 0) + 1


def for_model(state: dict) -> dict:
    return {"vessel_in_discussion": state.get("vessel"), "recent_things": state.get("entities") or [], "brain": state.get("brain")}
