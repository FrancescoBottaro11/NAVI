"""The tool catalogue (as in `toof_strumenti`): the only way the chat reads and changes anything.

Every tool runs in a savepoint: if it fails it leaves nothing half done. Writes always leave a row in the ledger.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import clock, models
from app.config import settings
from app.agent import actions, ledger, memories, trace, turn
from app.agent import state as state_svc
from app.agent.context import ValidContext
from app.agent.ledger import missing, refusal
from app.brain.text import contains, normalize, similar, stems, words
from app.data.faults import CARDS
from app.data.glossary import ENTRIES
from app.errors import http_message
from app.services import optimization, views

logger = logging.getLogger(__name__)


@dataclass
class AgentContext:
    db: Session
    user_id: str
    chat_id: str
    message: str
    history: list[dict]
    state: dict
    context: ValidContext | None = None
    attachments: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    confirmations: list[str] = field(default_factory=list)
    cards: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)

    def show(self, kind: str, data: Any, a: dict) -> None:
        if a.get("show"):
            self.cards.append({"type": kind, "data": data})

    def source(self, label: str, href: str) -> None:
        if not any(f["label"] == label for f in self.sources):
            self.sources.append({"label": label, "href": href})


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[[AgentContext, dict], dict]
    writes: bool = False
    # Identical requests within 24 hours are recognised as duplicates
    no_duplicates: bool = False


CATALOGUE: dict[str, Tool] = {}
VESSEL = {"type": "string", "description": "Vessel name or id. If missing, the vessel being discussed."}
SHOW = {"type": "boolean", "description": "True if the graphical card should also be shown to the person."}
WRITES: set[str] = set()


def _p(required: tuple[str, ...] = (), **properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def tool(name: str, description: str, parameters: dict | None = None, *, writes: bool = False, no_duplicates: bool = False):
    def register(f):
        CATALOGUE[name] = Tool(name, description, parameters or _p(), f, writes, no_duplicates)
        if writes:
            WRITES.add(name)
        return f

    return register


def definitions() -> list[dict]:
    from app.agent import writes  # noqa: F401 - registers the writing tools

    return [{"name": s.name, "description": s.description, "parameters": s.parameters} for s in CATALOGUE.values()]


# ----------------------------------------------------------------------------------------------------------- finding things


def named_vessels(db: Session, text: str) -> list[dict]:
    """The vessels written in the message, even with a typo."""
    t, ws, found = normalize(text), words(text), []
    for v in db.query(models.Vessel).order_by(models.Vessel.name).all():
        name = normalize(v.name)
        if contains(t, name):
            found.append((f" {t} ".find(f" {name} "), v))
        elif " " not in name:
            close = next((i for i, w in enumerate(ws) if len(w) >= 5 and similar(w, name)), None)
            if close is not None:
                found.append((t.find(ws[close]), v))
    return [{"id": v.id, "name": v.name} for _, v in sorted(found, key=lambda x: x[0])]


class Refused(Exception):
    def __init__(self, result: dict) -> None:
        self.result = result


def vessel_of(c: AgentContext, a: dict, field_: str = "vessel") -> models.Vessel:
    """The vessel in the argument, or the one being discussed. If it is unclear we ask: never act on the wrong vessel."""
    said = (a.get(field_) or "").strip()
    vessel = None
    if said:
        vessel = c.db.get(models.Vessel, said)
        if vessel is None:
            found = named_vessels(c.db, said)
            if len(found) == 1:
                vessel = c.db.get(models.Vessel, found[0]["id"])
        if vessel is None:
            names = [v.name for v in c.db.query(models.Vessel).order_by(models.Vessel.name).all()]
            raise Refused(refusal("not_found", f"I cannot find a vessel called “{said}”.", vessels=names))
    elif c.state.get("vessel"):
        vessel = c.db.get(models.Vessel, c.state["vessel"]["id"])
    if vessel is None:
        everyone = c.db.query(models.Vessel).order_by(models.Vessel.name).all()
        if len(everyone) == 1:
            vessel = everyone[0]
        else:
            raise Refused(missing("vessel", question="Which vessel are we talking about?", vessels=[v.name for v in everyone]))
    state_svc.set_vessel(c.state, vessel.id, vessel.name)
    return vessel


def _measurement_source(c: AgentContext, vessel: models.Vessel, m: models.Measurement | None) -> None:
    if m is not None:
        c.source(f"Measurement of {clock.long_date(m.taken_at)} · {vessel.name}", f"/vessels/{vessel.id}")


def _no_route(v: dict) -> dict:
    return {k: x for k, x in v.items() if k not in ("route", "progress")}


# ----------------------------------------------------------------------------------------------------------------- reading


@tool("fleet_status", "All vessels, from the most to the least expensive waste: health, consumption, open problems, waste in tonnes and dollars. For “how is the fleet”, “which vessel wastes most”, “how many problems do I have”.", _p(show=SHOW))
def _fleet(c, a):
    f = views.fleet(c.db)
    vessels = [_no_route(v) for v in f["vessels"]]
    c.show("ranking", {"vessels": vessels, "totals": f["totals"]}, a)
    c.source("Fleet status", "/fleet")
    return {"totals": f["totals"], "vessels": vessels}


@tool("get_vessel", "A vessel's full situation: route, engine, consumption against the new engine, daily waste, open problems, estimated CII rating, settings in use.", _p(vessel=VESSEL, show=SHOW))
def _vessel(c, a):
    vessel = vessel_of(c, a)
    d = views.detail(c.db, vessel)
    r = _no_route(views.summary(c.db, vessel))
    c.show("vessel", r, a)
    _measurement_source(c, vessel, views.latest_measurement(c.db, vessel.id))
    return {**r, "engine_card": d["engine_card"], "settings": [{k: v[k] for k in ("key", "name", "current", "unit", "min", "max")} for v in d["levers"]],
            "warnings": d["measurement"]["warnings"] if d["measurement"] else [], "notes": d["notes"], "slip_pct": d["slip_pct"], "savings": d["savings"]}


@tool("diagnose", "The problems found, with cause, model confidence, evidence, cost and remedy. Without a vessel, for the whole fleet. For “why does it burn so much”, “what problems does it have”, “what should I do”.", _p(vessel=VESSEL, whole_fleet={"type": "boolean"}, show=SHOW))
def _diagnose(c, a):
    if a.get("whole_fleet"):
        d = [views.diagnosis_dict(c.db, x) for x in views.active_diagnoses(c.db)]
        d.sort(key=lambda x: -x["cost"]["usd_day"])
        c.show("diagnosis", d, a)
        c.source("Open problems", "/problems")
        return {"diagnoses": d}
    vessel = vessel_of(c, a)
    m = views.latest_measurement(c.db, vessel.id)
    if m is None:
        raise Refused(refusal("unavailable", f"There is no measurement of {vessel.name} to analyse yet."))
    d = sorted((views.diagnosis_dict(c.db, x, vessel) for x in views.active_diagnoses(c.db, vessel.id)), key=lambda x: -x["cost"]["usd_day"])
    if d:
        c.show("diagnosis", d, a)
        for x in d:
            state_svc.add_entity(c.state, "diagnosis", x["id"], x["name"])
    _measurement_source(c, vessel, m)
    r = views.summary(c.db, vessel)
    return {"vessel_id": vessel.id, "vessel": vessel.name, "diagnoses": d, "sfoc": r["sfoc"], "expected": r["sfoc_expected"], "excess_g": r["excess_g"], "waste": r["waste"],
            "explained_g": m.analysis.get("explained_g"), "reliable": m.analysis.get("reliable"), "warnings": m.analysis.get("warnings", []), "chief_engineer": vessel.chief_engineer,
            "out_of_range": [{k: q[k] for k in ("name", "delta", "delta_unit", "status")} for q in views.quantities(m) if q["status"] != "ok"]}


@tool("get_measurements", "The latest full measurement: every quantity read, the value expected from the new engine and the deviation.", _p(vessel=VESSEL, quantity={"type": "string", "enum": list(views.QUANTITIES)}, show=SHOW))
def _measurements(c, a):
    vessel = vessel_of(c, a)
    m = views.latest_measurement(c.db, vessel.id)
    if m is None:
        raise Refused(refusal("unavailable", f"There is no measurement of {vessel.name} yet."))
    q = views.quantities(m)
    if a.get("quantity"):
        q = [x for x in q if x["key"] == a["quantity"]]
    _measurement_source(c, vessel, m)
    data = {"vessel_id": vessel.id, "vessel": vessel.name, "measurement": views.measurement_dict(m), "quantities": q}
    c.show("measurement", data, a)
    return data


@tool("get_cylinders", "Pressures and temperatures of each cylinder and how far each strays from the average.", _p(vessel=VESSEL, cylinder={"type": "integer"}, show=SHOW))
def _cylinders(c, a):
    vessel = vessel_of(c, a)
    m = views.latest_measurement(c.db, vessel.id)
    cyl = views.cylinders(m) if m else []
    if not cyl:
        raise Refused(refusal("unavailable", f"I do not have single-cylinder data for {vessel.name}."))
    if a.get("cylinder") and not any(x["n"] == a["cylinder"] for x in cyl):
        raise Refused(refusal("not_found", f"The engine of {vessel.name} has {len(cyl)} cylinders: there is no cylinder {a['cylinder']}."))
    problems = [{"cylinder": d.cylinder, "name": CARDS[d.fault].name} for d in views.active_diagnoses(c.db, vessel.id) if d.cylinder]
    _measurement_source(c, vessel, m)
    c.show("cylinders", {"vessel": vessel.name, "vessel_id": vessel.id, "cylinders": cyl, "selected": a.get("cylinder"), "problems": problems}, a)
    return {"vessel_id": vessel.id, "vessel": vessel.name, "cylinders": cyl, "problems": problems}


@tool("get_trend", "How a quantity changed over time (consumption, pressures, temperatures, waste in dollars, speed, hull).", _p(("quantity",), vessel=VESSEL, quantity={"type": "string", "enum": list(views.TRENDS)}, months={"type": "integer", "minimum": 1, "maximum": 36}, show=SHOW))
def _trend(c, a):
    vessel = vessel_of(c, a)
    r = views.trend(c.db, vessel, a["quantity"], int(a.get("months") or 12))
    if len(r["points"]) < 2:
        raise Refused(refusal("unavailable", f"There is not enough data on {vessel.name} in that period."))
    c.show("trend", r, a)
    c.source(f"History of {vessel.name}", f"/vessels/{vessel.id}")
    v = [p["value"] for p in r["points"]]
    n = max(1, len(v) // 4)
    return {**r, "start": round(sum(v[:n]) / n, 2), "end": round(sum(v[-n:]) / n, 2), "min": min(v), "max": max(v)}


@tool("engine_curve", "The shop test curve (the new engine) at every load, with the measurements taken on board on top.", _p(vessel=VESSEL, quantity={"type": "string", "enum": list(views.QUANTITIES)}, load={"type": "number", "description": "Fraction of maximum power, 0-1"}, show=SHOW))
def _curve(c, a):
    from app.physics.curves import ShopCurve

    vessel = vessel_of(c, a)
    k = a.get("quantity") or "sfoc"
    r = views.curve(c.db, vessel, k)
    c.show("curve", r, a)
    c.source(f"Shop test · {vessel.name}", f"/vessels/{vessel.id}")
    load, line = a.get("load"), r["line"]
    return {**r, "line": line[::4], "expected": round(ShopCurve(vessel.engine.shop_test).at(k, load), 1) if load and line else None, "load": load,
            "best": min(line, key=lambda p: p["value"]) if line and k == "sfoc" else None}


@tool("compare_vessels", "Puts two or more vessels side by side.", _p(("vessels",), vessels={"type": "array", "items": {"type": "string"}, "minItems": 2}, show=SHOW))
def _compare(c, a):
    before = c.state.get("vessel")
    found = [vessel_of(c, {"vessel": n}) for n in a["vessels"]]
    c.state["vessel"] = before
    if len({v.id for v in found}) < 2:
        raise Refused(missing("vessels", question="Which other vessel should I compare it with?", vessels=[v.name for v in c.db.query(models.Vessel).all()]))
    r = [_no_route(views.summary(c.db, v)) for v in found]
    c.show("comparison", r, a)
    c.source("Fleet status", "/fleet")
    return {"vessels": r}


@tool("calculate_savings", "How much can be saved: current waste, the account of savings, verified and provisional (never call a provisional one verified) and, if grams are given, what they are worth in money.", _p(vessel=VESSEL, whole_fleet={"type": "boolean"}, g_kwh={"type": "number"}, percent={"type": "number"}, show=SHOW))
def _savings(c, a):
    from app.physics import costs

    if a.get("whole_fleet"):
        f = views.fleet(c.db)
        t = f["totals"]
        r = views.savings(c.db)
        c.show("savings", r, a)
        c.source("Savings after the jobs", "/fleet")
        fuel_year = sum(v["fuel_t_day"] * c.db.get(models.Vessel, v["id"]).sea_days_per_year * v["cost_per_tonne"] for v in f["vessels"])
        return {"fleet": True, "waste": t["waste"], "savings": r, "fuel_bill_year": round(fuel_year), "one_percent_year": round(fuel_year / 100)}
    vessel = vessel_of(c, a)
    s, p = views.summary(c.db, vessel), views.prices(c.db)
    out = {"vessel_id": vessel.id, "vessel": vessel.name, "waste": s["waste"], "waste_engine": s["waste_engine"], "waste_hull": s["waste_hull"], "cost_per_tonne": s["cost_per_tonne"],
           "fuel_t_day": s["fuel_t_day"], "savings": views.savings(c.db, vessel.id, p)}
    g = a.get("g_kwh") or ((s["sfoc"] or 0) * a["percent"] / 100 if a.get("percent") else None)
    if g:
        out["scenario"] = {"g_kwh": round(g, 2), **{k: round(v, 2 if k == "t_day" else 0) for k, v in costs.waste_cost(g, vessel.engine.mcr_kw * (s["load"] or 0.7), vessel.fuel, vessel.eu_share, vessel.sea_days_per_year, p, costs.lng_cycle_of(vessel.engine)).items()}}
    c.show("savings", out["savings"], {"show": a.get("show") and out["savings"]["items"]})
    c.source(f"Account of {vessel.name}", f"/vessels/{vessel.id}")
    return out


@tool("simulate_adjustment", "“What if…?”: what happens to consumption and limits when a setting changes, touching nothing. Values are offsets from the factory setting. Each engine's settings are read with get_vessel.",
      _p(("adjustments",), vessel=VESSEL, adjustments={"type": "object", "additionalProperties": {"type": "number"}}, load={"type": "number"}, show=SHOW))
def _simulate(c, a):
    vessel = vessel_of(c, a)
    r = optimization.simulate(c.db, vessel, {k: float(v) for k, v in a["adjustments"].items()}, a.get("load"))
    r["levers"] = [{k: v[k] for k in ("key", "name", "unit")} for v in views.lever_dicts(vessel.engine)]
    r["saving"] = _savings(c, {"vessel": vessel.id, "g_kwh": abs(r["delta_g_kwh"]) or 0.001})["scenario"]
    c.show("simulation", r, a)
    return r


@tool("get_interventions", "Jobs planned or done, with due date and status.", _p(vessel=VESSEL, whole_fleet={"type": "boolean"}, open_only={"type": "boolean"}, show=SHOW))
def _interventions(c, a):
    vessel = None if a.get("whole_fleet") or not (a.get("vessel") or c.state.get("vessel")) else vessel_of(c, a)
    r = views.interventions(c.db, vessel.id if vessel else None, open_only=a.get("open_only", True))
    if r:
        c.show("interventions", r, a)
    for i in r[:6]:
        state_svc.add_entity(c.state, "intervention", i["id"], i["title"])
    c.source("Interventions", "/interventions")
    return {"vessel": vessel.name if vessel else None, "interventions": r}


@tool("get_optimizations", "Setting searches already done, with the advice and whether the saving was verified.", _p(vessel=VESSEL, show=SHOW))
def _optimizations(c, a):
    vessel = vessel_of(c, a) if a.get("vessel") or c.state.get("vessel") else None
    r = views.optimizations(c.db, vessel.id if vessel else None, 10)
    if r:
        c.show("optimization", r[0], a)
    c.source("Optimizations", "/optimize")
    return {"vessel": vessel.name if vessel else None, "optimizations": [{k: v for k, v in o.items() if k not in ("chart", "trials")} for o in r]}


@tool("get_settings", "Fuel prices, CO₂ cost and exchange rate used in the calculations.", _p(show=SHOW))
def _settings(c, a):
    from app.services.mutations import PRICE_SETTINGS

    p = views.prices(c.db)
    c.source("Settings", "/settings")
    r = {"items": [{"key": k, "name": n, "unit": u, "value": p[k]} for k, (n, u, _, _) in PRICE_SETTINGS.items()], "price_date": p["price_date"]}
    c.show("prices", r, a)
    return r


@tool("search_knowledge", "Explains a marine word or idea to someone who does not know it (SFOC, turbocharger, NOx, CII…), or a fault card.", _p(("question",), question={"type": "string"}, show=SHOW))
def _knowledge(c, a):
    entries = find_entries(a["question"])
    if not entries:
        return {"entries": []}
    c.show("term", entries[0], a)
    return {"entries": entries[:3]}


def find_entries(question: str) -> list[dict]:
    t, roots = normalize(question), set(stems(question))
    scores = []
    everything = ENTRIES + [{"id": s.code, "title": s.name, "keys": [s.name.lower()], "text": f"{s.plain} {s.why_fuel} How to check: {s.check} Remedy: {s.remedy}"} for s in CARDS.values()]
    for v in everything:
        exact = max((len(normalize(k)) for k in v["keys"] if contains(t, normalize(k))), default=0)
        common = max((len(roots & r) / len(r) for k in v["keys"] if (r := set(stems(k)))), default=0)
        p = 10 + exact if exact else (common * 5 if common >= 0.6 else 0)
        if p:
            scores.append((p, v))
    return [{k: v[k] for k in ("id", "title", "text")} for _, v in sorted(scores, key=lambda x: -x[0])]


@tool("get_memories", "The things the person asked to remember.")
def _memories(c, a):
    return {"memories": memories.for_context(c.db, c.user_id)}


@tool("get_reports", "Reports already created.", _p(show=SHOW))
def _reports(c, a):
    r = c.db.query(models.Report).order_by(models.Report.created_at.desc()).limit(10).all()
    c.source("Reports", "/reports")
    out = [{"id": x.id, "title": x.title, "kind": x.kind, "created_at": x.created_at.isoformat()} for x in r]
    if out:
        c.show("reports", out, a)
    return {"reports": out}


@tool("action_history", "What NAVI did recently in this chat and what can still be undone.")
def _history(c, a):
    return {"actions": actions.recent_in_chat(c.db, c.chat_id, c.user_id, 12)}


@tool("today_summary", "Things to look at today: serious problems, interventions falling due, pending proposals, old measurements.", _p(show=SHOW))
def _today(c, a):
    r = today(c.db, c.user_id)
    c.show("today", r, a)
    c.source("Fleet status", "/fleet")
    return r


def today(db: Session, user_id: str) -> dict:
    """Also for the chat's "Today" column."""
    f = views.fleet(db)
    items = []
    for d in sorted((views.diagnosis_dict(db, x) for x in views.active_diagnoses(db)), key=lambda x: (x["status"] == "in_progress", -x["cost"]["usd_day"])):
        if d["family"] == "measurement":
            items.append({"type": "data", "vessel_id": d["vessel_id"], "vessel": d["vessel"], "text": d["name"], "value": "Check sensor", "question": f"Can I trust {d['vessel']}'s data?", "weight": 900})
        elif d["status"] == "open":
            items.append({"type": "problem", "vessel_id": d["vessel_id"], "vessel": d["vessel"], "text": d["name"], "usd_day": d["cost"]["usd_day"], "severity": d["severity"],
                          "question": f"Why is {d['vessel']} burning so much?", "weight": d["cost"]["usd_day"]})
    for i in views.interventions(db, open_only=True):
        if i["due_date"] and date.fromisoformat(i["due_date"]) <= clock.in_days(7):
            when = date.fromisoformat(i["due_date"])
            items.append({"type": "due", "vessel_id": i["vessel_id"], "vessel": i["vessel"], "text": i["title"], "value": ("Overdue, due " if i["overdue"] else "Due ") + clock.relative(when), "overdue": i["overdue"],
                          "question": f"Tell me about the interventions on {i['vessel']}", "weight": 2000 if i["overdue"] else 1500})
    for z in actions.all_pending(db, user_id):
        items.append({"type": "confirmation", "vessel_id": z.vessel_id, "vessel": None, "text": z.label, "value": "Approval needed", "chat_id": z.chat_id, "weight": 3000})
    for v in f["vessels"]:
        if v["last_measurement"] is None or (clock.now_utc() - datetime.fromisoformat(v["last_measurement"])).days > 45:
            items.append({"type": "measurement", "vessel_id": v["id"], "vessel": v["name"], "text": "Old or missing measurement", "value": "New measurement needed",
                          "question": f"Write to {v['name']} to ask for a measurement", "weight": 700})
    items.sort(key=lambda x: -x.pop("weight"))
    return {"items": items[:8], "more": max(0, len(items) - 8), "totals": f["totals"]}


OPENABLE_PAGES = {"fleet": "/fleet", "problems": "/problems", "optimize": "/optimize", "interventions": "/interventions", "data": "/data", "reports": "/reports", "settings": "/settings", "vessel": "/vessels/"}


@tool("open_page", "Takes the person to a NAVI page.", _p(("page",), page={"type": "string", "enum": list(OPENABLE_PAGES)}, vessel=VESSEL))
def _open(c, a):
    href, name = OPENABLE_PAGES[a["page"]], a["page"].capitalize()
    if a["page"] == "vessel":
        vessel = vessel_of(c, a)
        href, name = f"/vessels/{vessel.id}", vessel.name
    elif a["page"] == "optimize" and (a.get("vessel") or c.state.get("vessel")):
        href += f"?vessel={vessel_of(c, a).id}"
    c.cards.append({"type": "navigate", "data": {"href": href, "name": name}})
    return {"opened": name}


# ---------------------------------------------------------------------------------------------------------------- execution

_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def _arguments(s: Tool, a: Any) -> tuple[dict, str | None]:
    """Basic check: a hosted model can get a type wrong or invent fields."""
    if not isinstance(a, dict):
        return {}, "arguments must be an object"
    props = s.parameters["properties"]
    clean = {k: v for k, v in a.items() if k in props and v is not None}
    for k, v in list(clean.items()):
        t = props[k].get("type")
        if t == "integer" and isinstance(v, float) and v.is_integer():
            clean[k] = v = int(v)
        if t in _TYPES and (not isinstance(v, _TYPES[t]) or (t in ("integer", "number") and isinstance(v, bool))):
            return {}, f"“{k}” must be of type {t}"
        if "enum" in props[k] and v not in props[k]["enum"]:
            return {}, f"“{k}” must be one of: {', '.join(map(str, props[k]['enum']))}"
    if absent := [k for k in s.parameters["required"] if k not in clean]:
        return {}, "missing " + ", ".join(absent)
    return clean, None


STEP_LABELS = {
    "fleet_status": "Reading the fleet", "get_vessel": "Reading the engine of {vessel}", "diagnose": "Diagnosing {vessel}", "get_cylinders": "Checking the cylinders of {vessel}",
    "get_trend": "Reading the history of {vessel}", "engine_curve": "Reading the engine curve of {vessel}", "compare_vessels": "Comparing the vessels",
    "calculate_savings": "Adding up the savings", "simulate_adjustment": "Simulating a setting for {vessel}", "optimize_adjustments": "Running the constrained optimisation for {vessel}",
    "apply_adjustment": "Preparing the adjustment proposal", "create_intervention": "Writing the intervention", "draft_message": "Drafting the message", "create_report": "Writing the report",
}


def step_label(c: AgentContext, name: str, arguments: Any) -> str:
    """What is being done, in words, for the progress shown while the answer is prepared."""
    said = str((arguments or {}).get("vessel") or "") if isinstance(arguments, dict) else ""
    found = (c.db.get(models.Vessel, said) or next((v for v in c.db.query(models.Vessel) if v.name.casefold() == said.casefold()), None)) if said else None
    vessel = found.name if found else (c.state.get("vessel") or {}).get("name") or "the vessel"
    text = STEP_LABELS.get(name) or name.replace("_", " ").capitalize()
    return text.format(vessel=vessel) + "…"


def execute(c: AgentContext, name: str, arguments: Any) -> dict:
    definitions()
    s = CATALOGUE.get(name)
    start = time.monotonic()
    if s is None:
        trace.record_tool(name[:60], 0, "error", "unknown")
        return {"error": f"The tool “{name}” does not exist."}
    a, defect = _arguments(s, arguments)
    key = ledger.operation_key(name, a) if s.writes else ""
    marks = (len(c.actions), len(c.confirmations), len(c.cards), len(c.sources))
    if s.writes and settings().demo_readonly and name != "optimize_adjustments":
        result = refusal("unavailable", "This is a read-only demonstration: nothing can be changed.")
    elif defect:
        result = refusal("invalid", f"Invalid arguments: {defect}.")
    elif s.no_duplicates and (done := ledger.done_recently(c.db, c.chat_id, key)) is not None:
        result = refusal("duplicate", f"I had already done that: {done.label}.", action_id=done.id)
    else:
        try:
            with turn.savepoint(c.db):
                result = s.run(c, {**a, "_key": key} if s.writes else a)
        except Refused as exc:
            result = exc.result
        except HTTPException as exc:
            result = refusal({404: "not_found", 409: "unavailable"}.get(exc.status_code, "invalid"), http_message(exc) or "That cannot be done.")
        except Exception:  # noqa: BLE001 - a broken tool must not bring down the turn
            logger.exception("Tool %s", name)
            result = refusal("error", ledger.ERROR_DETAIL)
        if ledger.INTERNAL_KEY in result:  # no cards or outcomes for something that was rolled back
            del c.actions[marks[0]:], c.confirmations[marks[1]:], c.cards[marks[2]:], c.sources[marks[3]:]
    outcome = ledger.classify(result)
    if s.writes and not outcome.ok:
        ledger.record_failure(c.db, user_id=c.user_id, chat_id=c.chat_id, tool=name, result=outcome, key=key)
    trace.record_tool(name, int((time.monotonic() - start) * 1000), "ok" if outcome.ok else ("error" if outcome.code == "error" else "refused"), None if outcome.ok else outcome.code)
    return ledger.strip_internal(result)
