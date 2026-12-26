"""A turn's answer has two channels that do not replace each other (as in `toof_risposta`):

- the OUTCOMES are written by the server from the ledger: confirmations of successful actions and a line for every failed attempt;
- the TEXT is written by the model and kept, unless the ledger contradicts it (it says "I created…" and nothing was created).
"""

from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from app import models
from app.agent import ledger, turn

# An attempt refused because data is missing is a question, not a failure
_HIDDEN = frozenset({"missing_data", "duplicate"})

WHAT = {
    "create_intervention": "create the intervention", "update_intervention": "update the intervention", "delete_intervention": "delete the intervention",
    "update_diagnosis": "update the diagnosis", "set_price": "change the price", "create_report": "create the report",
    "draft_message": "draft the message to the vessel", "remember": "save the memory", "forget": "forget the memory",
    "optimize_adjustments": "calculate the settings", "apply_adjustment": "prepare the adjustment", "add_measurement": "add the measurement",
    "import_file": "import the file", "create_vessel": "add the vessel", "update_vessel": "update the vessel", "delete_vessel": "delete the vessel",
    "decide_proposal": "decide the proposal", "undo_action": "undo the action",
}

NOTHING_DONE = "I have not done anything: tell me what you want and for which vessel."


def turn_failures(db: Session, chat_id: str) -> list[models.Action]:
    turn_id = turn.current_turn()
    if not turn_id or not chat_id:
        return []
    A = models.Action
    rows = db.query(A).filter(A.chat_id == chat_id, A.turn_id == turn_id, A.status == ledger.NOT_EXECUTED).order_by(A.created_at).all()
    return [r for r in rows if r.result_code not in _HIDDEN]


def failure_line(row: models.Action) -> str:
    what = WHAT.get(row.kind) or row.kind.replace("_", " ")
    reason = (row.result_detail or "").strip()
    return f"I could not {what}. {reason}".strip() if reason else f"I could not {what}: I saved nothing."


def outcomes_for_messages(db: Session, message_ids: list[str]) -> dict[str, list[dict]]:
    """For each message, the operations of its turn that the server did not execute."""
    if not message_ids:
        return {}
    A = models.Action
    rows = db.query(A).filter(A.message_id.in_(message_ids), A.status == ledger.NOT_EXECUTED).order_by(A.created_at).all()
    out: dict[str, list[dict]] = {}
    for r in rows:
        if r.result_code not in _HIDDEN:
            out.setdefault(r.message_id, []).append({"action_id": r.id, "kind": r.kind, "text": failure_line(r)})
    return out


# ---------------------------------------------------------------------------------------------------------- checks on the text


def _normalise(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", (text or "").lower()).split())


REPEATED_QUESTION_NOTE = (
    "SERVER NOTE: you are asking the same question as in your previous message, but the person has just answered. Use what they wrote "
    "(and reading tools if needed) to proceed; if that is not enough, say exactly what is missing in different words."
)
LOOK_FIRST_NOTE = (
    "SERVER NOTE: you are asking something without having looked at the data. Use the reading tools first (fleet_status, get_vessel, "
    "diagnose…); ask the person only what the data cannot tell you."
)


def repeated_question(text: str, history: list[dict] | None) -> bool:
    if "?" not in (text or ""):
        return False
    last = next((m for m in reversed(history or []) if m.get("role") != "user"), None)
    return last is not None and bool(_normalise(text)) and _normalise(last.get("text") or "") == _normalise(text)


def avoidable_question(text: str, tools_called: int) -> bool:
    """An answer that is only a question, without having read anything."""
    t = (text or "").strip()
    return tools_called == 0 and t.endswith("?") and len(t) < 240


_CLAIM = re.compile(
    r"\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:(?:already|just|now)\s+)?(?:created|added|scheduled|deleted|removed|moved|changed|updated|set|saved|recorded|"
    r"imported|applied|drafted|prepared|marked|undone|cancelled|canceled|sent)\b",
    re.IGNORECASE,
)
_DONE = re.compile(r"^\W*(?:ok(?:ay)?[,.]?\s+)?(?:all\s+)?(?:done|completed)\b[\s.!]*$", re.IGNORECASE)


def claims_without_doing(text: str, *, actions_in_turn: bool, writes_succeeded: bool) -> bool:
    """The text says it acted, but the ledger has no successful write in this turn."""
    if actions_in_turn or writes_succeeded:
        return False
    return bool(_CLAIM.search(text or "") or _DONE.match(text or ""))


# Numbers with technical units written by the model: they must come from a tool or the message, never from the model's memory
_UNITS = r"(g/kWh|bar|°C|degrees|kW|rpm|t/day|tonnes|dollars|\$|€|euros?|%)"
_NUMBER_UNIT = re.compile(rf"(?<![\w,.])([-+−]?\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|[-+−]?\d+(?:\.\d+)?)\s*{_UNITS}", re.IGNORECASE)
_CURRENCY_NUMBER = re.compile(r"([$€])\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")
_ANY_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _value(text: str) -> float | None:
    try:
        return abs(float(text.replace("−", "-").replace(",", "").lstrip("+")))
    except ValueError:
        return None


def unread_numbers(text: str, materials: list[str]) -> list[str]:
    """Numbers with units in the text that do not appear (not even rounded) in the tool results or the message."""
    known = set()
    for m in materials:
        for source in (m, re.sub(r"(?<=\d),(?=\d{3}\b)", "", m)):
            known |= {abs(float(n)) for n in _ANY_NUMBER.findall(source)}
    found = _NUMBER_UNIT.findall(text or "") + [(n, u) for u, n in _CURRENCY_NUMBER.findall(text or "")]
    out = []
    for raw, unit in found:
        v = _value(raw)
        if v is None or v <= 1:
            continue
        # "about 1,200 dollars" for 1,187 is fine; 1,900 is not
        if not any(abs(v - n) <= max(0.03 * v, 0.6) or abs(v - n * 100) <= max(0.03 * v, 0.6) for n in known):
            out.append(f"{raw} {unit}".strip())
    return out


def numbers_note(found: list[str]) -> str:
    return (
        "SERVER NOTE: these numbers do not come from any tool you used: " + ", ".join(found) + ". Rewrite the answer using only "
        "numbers read from tools, or read them now with the right tool."
    )


def material(result) -> str:
    return json.dumps(result, ensure_ascii=False, default=str)
