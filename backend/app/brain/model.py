"""The local brain behind the same interface as a hosted model. It keeps no memory of its own: at every call it reads the message
again, rebuilds the plan with the results already received and says the next step. What the next message needs travels in `memory`."""

from __future__ import annotations

import json
import re
import uuid
from datetime import date

from app.agent import trace
from app.agent.actions import is_confirmation, is_rejection
from app.agent.llm import LLM, AgentStep, Reply, ToolCall
from app.brain import entities as E
from app.brain.intents import Intent, recognise, split, vessels_in
from app.brain.plans import PLANS, Ctx, Answer
from app.brain.text import contains, normalize, words

# Intents that make sense repeated on another vessel ("and Scirocco?") or at another load ("and at 50%?")
REPEATABLE = {"vessel", "situation", "diagnosis", "data_trust", "measurements", "cylinders", "trend", "curve", "savings", "optimize", "cii", "position", "message", "report", "interventions", "simulate"}
# Without a vessel named, these talk about the whole fleet and not the one discussed before
FLEET_WIDE = {"fleet", "today", "prices", "price", "glossary", "help", "create_vessel", "remember"}


def _with(name: str, data: dict, text: str = "") -> Intent:
    return Intent(name, {k: v for k, v in (data or {}).items() if v is not None}, text)


def _complete_pending(text: str, pending: dict, intent: Intent, vessels: list[dict], today: date) -> Intent | None:
    """The person answered the previous question: resume from there."""
    needs, data, short = pending["needs"], dict(pending.get("data") or {}), len(words(text)) <= 8

    def resume(d, t=""):
        return _with(pending["intent"], d, " ".join(filter(None, [pending.get("text", ""), t])))

    if needs == "vessel" and vessels and short:
        return resume({**data, "vessel": vessels[0]["id"], "vessel_name": vessels[0]["name"]}, text)
    if needs == "vessels" and vessels:
        return resume(data, text)
    if needs == "due_date" and short and E.due_date(text, today):
        return resume(data, text)
    if needs in ("value", "power_kw", "load", "values") and re.search(r"\d", text) and (short or needs == "values"):
        t = normalize(text)
        if needs == "value":
            return resume({**data, "value": E.price(text) or E.number(re.search(r"\d+(?:[.,]\d+)*", t)[0])})
        if needs == "load" and (k := E.load(text) or E.load(f"at {text}%")):
            return resume({**data, "load": k})
        return resume({**data, "_needs": needs} if needs == "power_kw" else data, text)
    if needs == "item" and short and (E.fuel(text) or contains(normalize(text), "co2", "exchange rate")):
        return resume(data, text)
    if needs == "name" and short and intent.name in ("unknown", "vessel"):
        return resume({**data, "name": text.strip(" .!").title()})
    if needs in ("intervention", "title") and intent.name in ("unknown", "measurements", "glossary", "interventions", "vessel", "create_intervention", "curve") and len(words(text)) <= 14:
        return resume(data, text)
    return None


def understand(payload: dict) -> list[tuple[Intent, Ctx]]:
    """Message → one or more things to do, each with its vessel."""
    text = payload["message"]
    named, state = payload["named_vessels"], payload["conversation_state"]
    memory = state.get("brain") or {}
    discussed = state.get("vessel_in_discussion")

    def ctx(vessels, vessel):
        return Ctx(payload, vessels, vessel)

    if payload["attachments"] and not re.search(r"\b(?:write|report|schedule)\b", normalize(text)):
        return [(_with("import", {}, text), ctx(named, named[0] if named else None))]
    if is_confirmation(text) or is_rejection(text):
        yes = is_confirmation(text)
        if payload["open_proposals"]:
            return [(_with("yes" if yes else "no", {}, text), ctx([], discussed))]
        if yes and (o := memory.get("offer")):
            vessel = {"id": o["data"]["vessel"], "name": o["data"].get("vessel_name") or (discussed or {}).get("name", "")} if o["data"].get("vessel") else discussed
            return [(_with(o["intent"], o["data"], ""), ctx([], vessel))]
        if yes:
            return [(_with("yes_to_nothing", {}, text), ctx([], discussed))]
        return [(_with("no", {}, text), ctx([], discussed))]
    out, current = [], named[0] if named else discussed
    parts = split(text)
    for n_part, part in enumerate(parts):
        vessels = vessels_in(part, named)
        i = recognise(part, named)
        if n_part == 0 and (a := memory.get("pending")) and (resumed := _complete_pending(text, a, i, named, date.fromisoformat(payload["now"]["date"]))) is not None:
            vessel = vessels[0] if vessels else ({"id": resumed.data["vessel"], "name": resumed.data.get("vessel_name", "")} if resumed.data.get("vessel") else current)
            return [(resumed, ctx(named, vessel))]
        last = memory.get("last") or {}
        t = normalize(part)
        brief = len(words(part)) <= 5
        if last.get("intent") in REPEATABLE and brief:
            k = E.load(part) or E.load(re.sub(r"^and\s+", "", t))
            if vessels and i.name == "vessel" and re.match(r"^(?:and|what about|how about)\b|^(?:the )?\w+$", t):
                i = _with(last["intent"], last.get("data", {}), "")
            elif k and i.name in ("unknown", "measurements", "vessel", "situation") and last["intent"] in ("optimize", "curve", "simulate"):
                i = _with(last["intent"], {**last.get("data", {}), "load": k}, "")
            elif re.match(r"^(?:and|what about|how about) (?:for |on )?(?:the )?(?:whole |entire )?(?:fleet|all)\b", t):
                i = _with("savings" if last["intent"] == "savings" else last["intent"] if last["intent"] in ("report", "interventions", "cii", "diagnosis") else "fleet", {}, "fleet problems")
                out.append((i, ctx([], None)))
                continue
        if i.name == "simulate" and last.get("intent") == "simulate" and "lever" not in i.data and last.get("data", {}).get("lever"):
            i.data["lever"] = last["data"]["lever"]
        vessel = vessels[0] if vessels else current
        page = (payload.get("page_context") or {}).get("vessel")
        general = contains(t, "fleet", "all vessels", "all ships", "which vessel", "which ship", "which vessels", "which ships", "the vessels", "the ships", "everything")
        if i.name in FLEET_WIDE or (general and not vessels):
            vessel = None if i.name != "price" else vessel
        elif not vessels and i.name in ("diagnosis", "savings", "interventions", "cii", "report") and not page and len(words(part)) >= 3:
            # "what problems are there?", "how much are we wasting?": fleet questions, unless the sentence points to one vessel
            if re.search(r"\b(?:are there|do we have|are we|we are|we have|planned|open|most (?:serious|expensive|urgent|important|costly))\b", t) and not re.search(r"\b(?:this|it|its|her|here)\b", t):
                vessel = None
        out.append((i, ctx(vessels, vessel)))
        current = vessel or current
    return out


class LocalBrain(LLM):
    name = "local brain"
    writes_from_results = True

    def complete_with_tools(self, *, system: str, input_items: list, tools: list[dict], timeout: float = 40.0, answer_only: bool = False) -> AgentStep:
        trace.record_usage()
        payload = json.loads(input_items[0]["text"])
        results = [json.loads(x["output"]) for x in input_items if x.get("navi") == "result"]
        gen = self._plan(payload)
        try:
            step = next(gen)
            for r in results:
                step = gen.send(r)
        except StopIteration as end:
            return AgentStep(reply=end.value)
        if answer_only:
            return AgentStep(reply=Reply(text="I am stopping here: it was a long request and I have not finished it all. Ask me for the rest in another message."))
        return AgentStep(calls=[ToolCall(id=f"c_{uuid.uuid4().hex[:8]}", name=step.name, arguments=step.arguments)], raw=[])

    @staticmethod
    def _plan(payload: dict):
        things = understand(payload)
        texts, followups, offer, pending, last = [], [], None, None, None
        next_vessel: dict | None = None
        for i, c in things:
            if c.vessel is None and next_vessel and i.name not in FLEET_WIDE and len(things) > 1:
                c.vessel = next_vessel
            r: Answer = yield from PLANS[i.name](c, i)
            if r.text:
                texts.append(r.text)
            followups, offer, pending = r.followups, r.offer, r.pending
            if pending and c.vessel and pending["needs"] not in ("vessel", "vessels") and i.name != "create_vessel":
                pending["data"] = {"vessel": c.vessel["id"], "vessel_name": c.vessel.get("name", ""), **pending["data"]}
            next_vessel = c.vessel or ({"id": r.offer["data"]["vessel"], "name": r.offer["data"].get("vessel_name", "")} if r.offer and r.offer["data"].get("vessel") else None)
            if i.name in REPEATABLE:
                q = E.quantity(i.text) if i.name in ("trend", "measurements") else None
                last = {"intent": i.name, "data": {k: v for k, v in {**i.data, "quantity": i.data.get("quantity") or q, "months": i.data.get("months")}.items()
                                                  if v is not None and k not in ("vessel", "vessel_name", "diagnosis_id", "optimization_id")}}
            if pending:  # something is missing: the rest waits for the answer
                break
        if last is None and things[-1][0].name in ("yes", "no", "apply", "thanks", "undo", "glossary"):
            last = (payload["conversation_state"].get("brain") or {}).get("last")  # the subject stays the same
        memory = {k: v for k, v in {"offer": offer, "pending": pending, "last": last}.items() if v}
        return Reply(text="\n\n".join(texts), followups=[s for s in followups if s], memory=memory or None)
