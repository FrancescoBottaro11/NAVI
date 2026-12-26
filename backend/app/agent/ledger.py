"""Operations ledger (as in `toof_registro`): one row for every call to a writing tool, even when it fails.

- `refusal(code, text)`: how a tool says no, with a code that stays internal;
- `classify(result)`: success, or why not;
- `operation_key(...)`: fingerprint of the request, to notice duplicates.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app import clock, models
from app.agent import turn
from app.constants import RESULT_CODES

NOT_EXECUTED = "not_executed"
ERROR_DETAIL = "The tool did not work: I saved nothing."
# Internal key: tools write it, `classify` reads it, `execute` removes it before sending the result to the model
INTERNAL_KEY = "_result_code"
DUPLICATE_WINDOW = timedelta(hours=24)

_TEXTS = {
    "not_found": "I did not find what was needed.",
    "duplicate": "It is already done or already proposed.",
    "unavailable": "This is not available right now.",
    "missing_data": "Some data is missing.",
    "invalid": "The data is not valid.",
    "error": ERROR_DETAIL,
}


def new_turn_id() -> str:
    return f"turn_{uuid.uuid4().hex[:12]}"


def refusal(code: str, text: str, **extra: Any) -> dict:
    if code not in RESULT_CODES or code == "ok":
        raise ValueError(f"code not allowed for a refusal: {code!r}")
    return {"error": text, **extra, INTERNAL_KEY: code}


def missing(*fields: str, question: str, **extra: Any) -> dict:
    """The tool cannot proceed: it says what is missing and which question to ask."""
    return {"missing": list(fields), "question": question, **extra, INTERNAL_KEY: "missing_data"}


def strip_internal(result: Any) -> Any:
    if isinstance(result, dict) and INTERNAL_KEY in result:
        return {k: v for k, v in result.items() if k != INTERNAL_KEY}
    return result


@dataclass(frozen=True)
class Classification:
    ok: bool
    code: str
    detail: str | None = None


def truncate(text: str | None) -> str | None:
    if text is None:
        return None
    t = " ".join(str(text).split())
    return t[:500] or None


def classify(result: Any) -> Classification:
    if not isinstance(result, dict):
        return Classification(False, "error", ERROR_DETAIL)
    code = result.get(INTERNAL_KEY)
    if code is None and "missing" in result:
        code = "missing_data"
    if code is None and "error" in result:
        code = "invalid"
    if code and code != "ok":
        text = result.get("error") or result.get("question") or _TEXTS.get(code, ERROR_DETAIL)
        return Classification(False, code, truncate(text))
    return Classification(True, "ok")


# ------------------------------------------------------------------------------------------------------- key and duplicates


def _norm(v: Any) -> Any:
    if isinstance(v, str):
        return " ".join(unicodedata.normalize("NFC", v).casefold().split())
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in sorted(v.items()) if x is not None}
    if isinstance(v, (list, tuple)):
        return [_norm(x) for x in v]
    return v


# The arguments that say "what" is being done: two requests with the same essentials are the same request
ESSENTIALS: dict[str, tuple[str, ...]] = {
    "create_intervention": ("vessel_id", "title"),
    "draft_message": ("vessel_id", "subject", "text"),
    "create_report": ("vessel_id", "kind"),
    "remember": ("text",),
    "add_measurement": ("vessel_id", "values"),
    "import_file": ("file_id",),
    "create_vessel": ("name",),
}


def operation_key(tool: str, arguments: dict) -> str:
    fields = ESSENTIALS.get(tool)
    data = {k: arguments.get(k) for k in fields} if fields else dict(arguments)
    text = json.dumps([tool, _norm(data)], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def done_recently(db: Session, chat_id: str, key: str) -> models.Action | None:
    """The same request, already executed in this chat in the last 24 hours and not undone."""
    A = models.Action
    since = clock.now_utc() - DUPLICATE_WINDOW
    return db.query(A).filter(A.chat_id == chat_id, A.operation_key == key, A.status.in_(("executed", "confirmed")), A.created_at >= since).order_by(A.created_at.desc()).first()


def record_failure(db: Session, *, user_id: str, chat_id: str, tool: str, result: Classification, key: str) -> models.Action:
    """The row of an attempt that did not become an action."""
    now = clock.now_utc()
    row = models.Action(
        id=f"az_{uuid.uuid4().hex[:12]}", chat_id=chat_id, user_id=user_id, turn_id=turn.current_turn(), kind=tool,
        params={}, status=NOT_EXECUTED, label="", created_at=now, decided_at=now, decided_by="system",
        result_code=result.code, result_detail=result.detail, operation_key=key,
    )
    db.add(row)
    db.flush()
    return row


def assign_message(db: Session, turn_id: str, message_id: str) -> None:
    """The turn's rows learn which message presented them."""
    db.query(models.Action).filter(models.Action.turn_id == turn_id, models.Action.message_id.is_(None)).update(
        {models.Action.message_id: message_id}, synchronize_session=False)
