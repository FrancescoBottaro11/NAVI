"""The agent loop (as in `toof_agente`): at most 8 rounds and 90 seconds, 40 seconds per call.

The server does not send the model the list of vessels or the data: the model asks for them with tools. Writes go through the
policy table (`action_types.TYPES`): at once with "Undo", or waiting for a "yes".
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app import clock
from app.agent import actions, capabilities, memories, response, tools, trace
from app.agent import state as state_svc
from app.agent.context import ValidContext
from app.agent.llm import Reply, get_llm
from app.agent.prompt import system_prompt
from app.errors import MalformedResponse, ModelError, is_temporary

logger = logging.getLogger(__name__)

MAX_ROUNDS = 8
MAX_SECONDS = 90.0
MAX_CALL_SECONDS = 40.0
RETRY_PAUSES = (1.0, 3.0)
MIN_SECONDS_FOR_RETRY = 15.0

LAST_ROUND_NOTE = "SERVER NOTE: this is the last round, you cannot use tools any more. Answer now with what you have read and done, and say clearly what you have not completed."
TOO_LONG = "This is taking too long, so I am stopping here. Please try again with a more precise request, for example with the vessel's name."
STOPPED = "I stopped here: apart from what you see above, I did not complete the rest."
EMPTY = "I found nothing to tell you about that. Try asking another way."


@dataclass
class TurnReply:
    text: str
    actions: list[dict] = field(default_factory=list)
    cards: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    followups: list[str] = field(default_factory=list)


def _model_step(llm, *, start: float, **request):
    """One model call with retries on temporary errors, within the turn's time. Retrying duplicates nothing: tools run here,
    between one call and the next."""
    attempt, redone = 0, False
    while True:
        left = MAX_SECONDS - (time.monotonic() - start)
        try:
            return llm.complete_with_tools(timeout=min(MAX_CALL_SECONDS, max(left, 1.0)), **request)
        except MalformedResponse:
            if redone or MAX_SECONDS - (time.monotonic() - start) < MIN_SECONDS_FOR_RETRY:
                raise
            redone = True
            trace.record_tool("malformed_reply", 0, "ok", "retry")
        except ModelError as exc:
            if not is_temporary(exc) or attempt >= len(RETRY_PAUSES):
                raise
            pause = RETRY_PAUSES[attempt]
            if MAX_SECONDS - (time.monotonic() - start) - pause < MIN_SECONDS_FOR_RETRY:
                raise
            attempt += 1
            trace.record_tool("model_retry", 0, "ok", exc.code)
            time.sleep(pause)


def _compose(c: tools.AgentContext, r: Reply, writes_succeeded: bool, writes_from_results: bool = False) -> TurnReply:
    """Outcomes from the ledger, text from the model. The text is replaced only when the ledger contradicts it."""
    text = (r.text or "").strip()
    failures = response.turn_failures(c.db, c.chat_id)
    if response.claims_without_doing(text, actions_in_turn=bool(c.actions), writes_succeeded=writes_succeeded):
        trace.record_tool("false_claim", 0, "error")
        text = "" if failures else response.NOTHING_DONE
    parts = [x for x in c.confirmations if x and x not in text]
    if text:
        parts.append(text)
    if not writes_from_results or not text:  # the local brain has already written why it refused
        parts += [response.failure_line(f) for f in failures if response.failure_line(f) not in text]
    return TurnReply(text="\n\n".join(parts) or EMPTY, actions=list(c.actions), cards=list(c.cards), sources=list(c.sources), followups=[s for s in r.followups if s][:4])


def _early_end(c: tools.AgentContext) -> TurnReply:
    if not c.actions and not c.cards:
        return TurnReply(text=TOO_LONG)
    return TurnReply(text="\n\n".join([x for x in c.confirmations if x] + [STOPPED]), actions=list(c.actions), cards=list(c.cards), sources=list(c.sources))


def answer(db: Session, *, user_id: str, chat_id: str, message: str, history: list[dict], state: dict, attachments: list[dict] | None = None,
           context: ValidContext | None = None, on_event: Callable[[str, dict], None] | None = None) -> TurnReply:
    llm = get_llm()
    c = tools.AgentContext(db=db, user_id=user_id, chat_id=chat_id, message=message, history=history, state=state, context=context, attachments=attachments or [])
    if context is not None and context.vessel is not None:
        state_svc.set_vessel(state, context.vessel.id, context.vessel.name)
    definitions = tools.definitions()
    payload = {
        "message": message,
        "capabilities": capabilities.for_model(definitions, llm.name),
        "now": clock.now_for_model(),
        "history": history,
        "conversation_state": state_svc.for_model(state),
        "memories": memories.for_context(db, user_id),
        "person_name": memories.user_name(db, user_id) or None,
        "page_context": context.for_model() if context is not None else None,
        "named_vessels": tools.named_vessels(db, message),
        # Proposals a typed "yes"/"no" can decide, and the latest actions, read from the ledger
        "open_proposals": [{"action_id": r.id, "kind": r.kind, "description": r.label, "vessel_id": r.vessel_id} for r in actions.open_proposals(db, chat_id, user_id)],
        "recent_actions": actions.recent_in_chat(db, chat_id, user_id),
        "attachments": attachments or [],
    }
    items: list = [{"navi": "user", "text": json.dumps(payload, ensure_ascii=False, default=str)}]
    materials = [message, *[m.get("text") or "" for m in history]]
    corrected: set[str] = set()  # each check after the answer runs once per turn
    calls = 0
    writes_succeeded = False
    start = time.monotonic()

    def correct(key: str, r: Reply, note: str, raw: list) -> None:
        corrected.add(key)
        trace.record_tool(key, 0, "corrected")
        items.extend(raw or [{"navi": "model", "text": r.text}])  # history only grows, it is never rewritten
        items.append({"navi": "user", "text": note})

    for round_no in range(MAX_ROUNDS):
        if MAX_SECONDS - (time.monotonic() - start) <= 0:
            return _early_end(c)
        last = round_no == MAX_ROUNDS - 1
        if last:
            items.append({"navi": "user", "text": LAST_ROUND_NOTE})
            corrected |= {"avoidable_question", "repeated_question", "unread_numbers"}
        step = _model_step(llm, start=start, system=system_prompt(), input_items=items, tools=definitions, answer_only=last)
        if step.reply is not None:
            r = step.reply
            if not llm.writes_from_results:  # checks for a hosted model: the local brain writes only from results
                if "avoidable_question" not in corrected and response.avoidable_question(r.text, calls):
                    correct("avoidable_question", r, response.LOOK_FIRST_NOTE, step.raw)
                    continue
                if "repeated_question" not in corrected and response.repeated_question(r.text, history):
                    correct("repeated_question", r, response.REPEATED_QUESTION_NOTE, step.raw)
                    continue
                found = [] if "unread_numbers" in corrected else response.unread_numbers(r.text, materials)
                if found:
                    correct("unread_numbers", r, response.numbers_note(found), step.raw)
                    continue
            state["brain"] = r.memory
            return _compose(c, r, writes_succeeded, llm.writes_from_results)
        items.extend(step.raw)
        for call in step.calls:
            calls += 1
            if on_event is not None:
                on_event("step", {"tool": call.name, "label": tools.step_label(c, call.name, call.arguments)})
            result = tools.execute(c, call.name, call.arguments)
            if call.name in tools.WRITES and isinstance(result, dict) and "error" not in result and "missing" not in result:
                writes_succeeded = True
            text = response.material(result)
            materials.append(text)
            items.append({"navi": "result", "id": call.id, "name": call.name, "output": text})
    return _early_end(c)
