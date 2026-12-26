"""The tools that change something (as in `toof_scritture`). The policy (at once or with confirmation) is in `action_types.TYPES`."""

from __future__ import annotations

from datetime import date

from fastapi import HTTPException

from app import clock, models
from app.errors import http_message
from app.agent import actions, memories
from app.agent import state as state_svc
from app.agent.ledger import missing, refusal
from app.agent.tools import SHOW, VESSEL, AgentContext, Refused, _p, tool, vessel_of
from app.constants import DIAGNOSIS_STATES, FUELS, INTERVENTION_STATES, LOCATION_TEXT, LOCATIONS, PRIORITIES, STATE_TEXT
from app.errors import http_error
from app.services import importer, mutations, optimization, views


def _rows(*pairs) -> list[dict]:
    return [{"name": k, "value": str(v)} for k, v in pairs if v not in (None, "")]


def _lower_first(t: str) -> str:
    return t[0].lower() + t[1:]


def _done(c: AgentContext, a: dict, kind: str, label: str, ref_type: str, ref_id: str, *, params: dict | None = None, vessel_id=None, details=None, confirmation: str = "") -> models.Action:
    r = actions.record_executed(c.db, user_id=c.user_id, chat_id=c.chat_id, kind=kind, label=label, ref_type=ref_type, ref_id=ref_id, params=params, vessel_id=vessel_id, details=details, key=a.get("_key"), detail=confirmation or None)
    c.actions.append(actions.card(r))
    if confirmation:
        c.confirmations.append(confirmation)
    return r


def _proposal(c: AgentContext, a: dict, kind: str, label: str, ref_type: str, ref_id: str, params: dict, *, vessel_id=None, details=None) -> dict:
    r, existed = actions.propose_or_reuse(c.db, user_id=c.user_id, chat_id=c.chat_id, kind=kind, label=label, ref_type=ref_type, ref_id=ref_id, params=params, vessel_id=vessel_id, details=details, key=a.get("_key"))
    c.actions.append(actions.card(r))
    return {"waiting_for_confirmation": True, "action_id": r.id, "description": label, "already_proposed": existed}


# ------------------------------------------------------------------------------------------------------------- adjustments


@tool("optimize_adjustments", "Looks for the engine settings that burn less while staying within limits (constrained Bayesian optimisation) and saves the result. Changes nothing on board.", _p(vessel=VESSEL, load={"type": "number", "description": "Fraction of maximum power, 0-1. If missing, today's load."}, show=SHOW), writes=True)
def _optimize(c, a):
    vessel = vessel_of(c, a)
    if a.get("load") and not 0.35 <= a["load"] <= 0.95:
        raise http_error(422, "load", "I can look for settings between 35% and 95% load.")
    d = views.optimization_dict(c.db, optimization.calculate(c.db, vessel, a.get("load")))
    state_svc.add_entity(c.state, "optimization", d["id"], f"Settings of {vessel.name}")
    c.show("optimization", d, a)
    c.source(f"Optimization · {vessel.name}", f"/optimize?vessel={vessel.id}")
    return {k: v for k, v in d.items() if k not in ("chart", "trials")} | {"trial_count": len(d["trials"]), "mode": d["chart"]["mode"], "advice_confidence": d["chart"]["advice_confidence"], "warnings": d["chart"]["warnings"], "next_trial": d["chart"].get("next_trial"), "chief_engineer": vessel.chief_engineer}


@tool("apply_adjustment", "Proposes to record the latest recommended setting as applied. Needs the person's confirmation. NAVI does not control the engine: the Chief Engineer does.", _p(vessel=VESSEL, optimization_id={"type": "string"}), writes=True)
def _apply(c, a):
    vessel = vessel_of(c, a)
    q = c.db.query(models.Optimization).filter_by(vessel_id=vessel.id)
    o = q.filter_by(id=a["optimization_id"]).first() if a.get("optimization_id") else q.order_by(models.Optimization.created_at.desc()).first()
    if o is None or o.status not in ("calculated", "proposed"):
        raise Refused(missing("optimization", question=f"There is no new setting to apply on {vessel.name}: I have to calculate it first. Shall I?"))
    d = views.optimization_dict(c.db, o)
    if not d["changes"]:
        raise Refused(refusal("invalid", "The current settings are already the best: there is nothing to apply."))
    o.status = "proposed"
    rows = [{"name": v["name"], "value": f"{v['from']:.1f} → {v['to']:.1f} {v['unit']}".strip()} for v in d["adjustments"] if v["from"] != v["to"]]
    rows += _rows(("Expected saving", f"{d['saving_g_kwh']:.1f} g/kWh, about ${round(d['saving']['usd_day'], -1):,.0f} a day"))
    return _proposal(c, a, "apply_adjustment", f"New setting for {vessel.name}", "engine", vessel.id, {"optimization_id": o.id, "baseline": o.baseline}, vessel_id=vessel.id, details=rows) | {"vessel": vessel.name, "simulated": vessel.is_demo}


# ----------------------------------------------------------------------------------------------------------- interventions


def _diagnosis_from(c: AgentContext, vessel: models.Vessel, a: dict) -> models.Diagnosis | None:
    if a.get("diagnosis_id"):
        d = c.db.get(models.Diagnosis, a["diagnosis_id"])
        if d is None or d.vessel_id != vessel.id:
            raise Refused(refusal("not_found", "This problem no longer exists."))
        return d
    return None


@tool("create_intervention", "Schedules a job on a vessel. If it comes from a problem found, pass diagnosis_id: title, location and priority fill in by themselves.", _p(
    vessel=VESSEL, diagnosis_id={"type": "string"}, title={"type": "string"}, description={"type": "string"}, priority={"type": "string", "enum": list(PRIORITIES)},
    location={"type": "string", "enum": list(LOCATIONS)}, due_date={"type": "string", "description": "YYYY-MM-DD"},
), writes=True)
def _create_intervention(c, a):
    vessel = vessel_of(c, a)
    d = _diagnosis_from(c, vessel, a)
    I = models.Intervention
    if d is not None and (open_ := c.db.query(I).filter(I.diagnosis_id == d.id, I.status != "done").first()):
        state_svc.add_entity(c.state, "intervention", open_.id, open_.title)
        raise Refused(refusal("duplicate", f"There is already an open intervention for this problem: “{open_.title}”.", intervention_id=open_.id))
    before = d.status if d else None
    i = mutations.create_intervention(c.db, vessel, diagnosis=d, title=a.get("title", ""), description=a.get("description", ""), priority=a.get("priority"), location=a.get("location"), due_date=_date(a.get("due_date")))
    v = views.intervention_dict(c.db, i)
    state_svc.add_entity(c.state, "intervention", i.id, i.title)
    _done(c, a, "create_intervention", i.title, "intervention", i.id, params={"diagnosis_id": d.id if d else None, "diagnosis_status": before}, vessel_id=vessel.id,
          details=_rows(("Vessel", vessel.name), ("Where", LOCATION_TEXT[i.location].capitalize()), ("Priority", i.priority.capitalize()), ("Due", clock.long_date(i.due_date) if i.due_date else None)),
          confirmation=f"I created the intervention for {vessel.name}: {_lower_first(i.title)}.")
    return {"created": True, "intervention": v}


def _date(t: str | None) -> date | None:
    if not t:
        return None
    try:
        return date.fromisoformat(t[:10])
    except ValueError:
        raise http_error(422, "due_date", "I do not understand the date: write it like March 15 or 2027-03-15.") from None


def _intervention_from(c: AgentContext, a: dict) -> models.Intervention:
    if a.get("intervention_id"):
        return mutations.intervention_or_404(c.db, a["intervention_id"])
    open_ = views.interventions(c.db, (c.state.get("vessel") or {}).get("id"), open_only=True)
    if len(open_) == 1:
        return mutations.intervention_or_404(c.db, open_[0]["id"])
    raise Refused(missing("intervention", question="Which intervention?" if open_ else "There are no open interventions.", interventions=[{"id": i["id"], "title": i["title"], "vessel": i["vessel"]} for i in open_[:8]]))


@tool("update_intervention", "Changes an intervention: status (todo, in_progress, done), due date, priority, location, title.", _p(
    intervention_id={"type": "string"}, status={"type": "string", "enum": list(INTERVENTION_STATES)}, due_date={"type": "string"},
    priority={"type": "string", "enum": list(PRIORITIES)}, location={"type": "string", "enum": list(LOCATIONS)}, title={"type": "string"},
), writes=True)
def _update_intervention(c, a):
    i = _intervention_from(c, a)
    changes = {k: a[k] for k in ("status", "due_date", "priority", "location", "title") if k in a}
    if not changes:
        raise Refused(missing("change", question="What should I change about the intervention: due date, priority, location or status?"))
    if "due_date" in changes:
        changes["due_date"] = _date(changes["due_date"])
    if all(getattr(i, k) == v for k, v in changes.items()):
        raise Refused(refusal("duplicate", "It is already like that: there was nothing to change."))
    vessel = c.db.get(models.Vessel, i.vessel_id)
    state_svc.set_vessel(c.state, vessel.id, vessel.name)
    state_svc.add_entity(c.state, "intervention", i.id, i.title)
    before = {k: (v.isoformat() if isinstance(v := getattr(i, k), date) else v) for k in mutations.INTERVENTION_FIELDS}
    snap = mutations.snapshot(c.db, vessel) if changes.get("status") == "done" else None
    result = mutations.update_intervention(c.db, i, changes)
    sentences = {
        "status": {"done": f"I marked as done: {i.title}.", "in_progress": f"I marked as in progress: {i.title}.", "todo": f"I put it back on the to-do list: {i.title}."}.get(i.status),
        "due_date": f"I moved the due date of “{i.title}” to {clock.long_date(i.due_date)}." if i.due_date else "I removed the due date.",
        "priority": f"“{i.title}” now has {i.priority} priority.", "location": f"“{i.title}” will be done {LOCATION_TEXT[i.location]}.", "title": f"The intervention is now called “{i.title}”.",
    }
    text = " ".join(filter(None, [*(sentences[k] for k in changes), result]))
    _done(c, a, "update_intervention", i.title, "intervention", i.id, params={"before": before, "snapshot": snap}, vessel_id=vessel.id,
          details=_rows(("Vessel", vessel.name), ("Status", STATE_TEXT[i.status].capitalize()), ("Due", clock.long_date(i.due_date) if i.due_date else None), ("Priority", i.priority.capitalize())), confirmation=text)
    r = views.summary(c.db, vessel)
    latest = views.latest_measurement(c.db, vessel.id)
    return {"updated": True, "intervention": views.intervention_dict(c.db, i), "outcome": result, "sfoc_rise": latest.analysis.get("sfoc_rise") if latest else None,
            "remaining_problems": [p["name"] for p in r["problems"]], "vessel": vessel.name}


@tool("delete_intervention", "Proposes to delete an intervention. Needs confirmation.", _p(intervention_id={"type": "string"}), writes=True)
def _delete_intervention(c, a):
    i = _intervention_from(c, a)
    vessel = c.db.get(models.Vessel, i.vessel_id)
    return _proposal(c, a, "delete_intervention", f"Delete “{i.title}”", "intervention", i.id, {"version": i.version}, vessel_id=vessel.id, details=_rows(("Vessel", vessel.name), ("Status", STATE_TEXT[i.status].capitalize())))


@tool("update_diagnosis", "Changes a problem's status: open, in_progress, resolved, dismissed (false alarm).", _p(("diagnosis_id", "status"), diagnosis_id={"type": "string"}, status={"type": "string", "enum": list(DIAGNOSIS_STATES)}, note={"type": "string"}), writes=True)
def _update_diagnosis(c, a):
    d = c.db.get(models.Diagnosis, a["diagnosis_id"])
    if d is None:
        raise Refused(refusal("not_found", "This problem no longer exists."))
    if d.status == a["status"]:
        raise Refused(refusal("duplicate", "It is already like that."))
    vessel, before = c.db.get(models.Vessel, d.vessel_id), {"status": d.status, "note": d.note}
    mutations.mark_diagnosis(c.db, d, a["status"], a.get("note", ""))
    name = views.fault_name(d)
    what = {"dismissed": "I set the problem aside", "resolved": "I marked as resolved", "in_progress": "I marked as in progress", "open": "I reopened"}[a["status"]]
    _done(c, a, "update_diagnosis", name, "diagnosis", d.id, params={"before": before}, vessel_id=vessel.id, details=_rows(("Vessel", vessel.name), ("Status", STATE_TEXT[a["status"]].capitalize())),
          confirmation=f"{what}: {_lower_first(name)}, {vessel.name}.")
    return {"updated": True, "status": d.status}


# ----------------------------------------------------------------------------------------------- prices, reports, messages


@tool("set_price", "Changes a price used in the calculations: fuel ($/t), European CO₂ (€/t) or exchange rate.", _p(("item", "value"), item={"type": "string", "enum": list(mutations.PRICE_SETTINGS)}, value={"type": "number"}), writes=True)
def _price(c, a):
    name, unit, *_ = mutations.PRICE_SETTINGS[a["item"]]
    when = views.prices(c.db)["price_date"]
    previous = mutations.set_price(c.db, a["item"], a["value"])
    dec = 2 if a["item"] == "eur_usd_rate" else 0 if float(a["value"]).is_integer() else 1
    new, old = f"{a['value']:,.{dec}f}", f"{previous:,.{2 if dec == 2 else 0 if float(previous).is_integer() else 1}f}"
    _done(c, a, "set_price", name, "setting", a["item"], params={"before": previous, "date": when}, details=_rows(("Before", f"{old} {unit}"), ("Now", f"{new} {unit}")),
          confirmation=f"I updated the calculations. {name}: {new} {unit} (before {old}).")
    return {"updated": True, "before": previous, "now": a["value"], "fleet_waste": views.fleet(c.db)["totals"]["waste"]}


@tool("create_report", "Creates a report to print or share, for one vessel or the whole fleet.", _p(vessel=VESSEL, whole_fleet={"type": "boolean"}), writes=True)
def _report(c, a):
    vessel = None if a.get("whole_fleet") else vessel_of(c, a)
    r = mutations.create_report(c.db, vessel)
    c.cards.append({"type": "report", "data": {"id": r.id, "title": r.title, "kind": r.kind, "vessel": vessel.name if vessel else None}})
    _done(c, a, "create_report", r.title, "report", r.id, vessel_id=vessel.id if vessel else None, confirmation="I created the report: you can open it, print it or save it as PDF.")
    return {"created": True, "report_id": r.id, "title": r.title}


@tool("draft_message", "Drafts a message to the Chief Engineer, about a problem, a setting, or with free text. NAVI does not send it: the person copies it or opens it in their mail.", _p(
    vessel=VESSEL, diagnosis_id={"type": "string"}, optimization_id={"type": "string"}, text={"type": "string"},
), writes=True)
def _message(c, a):
    vessel = vessel_of(c, a)
    o = c.db.get(models.Optimization, a["optimization_id"]) if a.get("optimization_id") else None
    m = mutations.draft_message(c.db, vessel, diagnosis=_diagnosis_from(c, vessel, a), optimization_run=o if o and o.vessel_id == vessel.id else None, text=a.get("text", ""))
    c.cards.append({"type": "message", "data": {"id": m.id, "vessel": vessel.name, "recipient": vessel.chief_engineer, "subject": m.subject, "text": m.body}})
    _done(c, a, "draft_message", m.subject, "message", m.id, vessel_id=vessel.id, confirmation=f"I drafted the message for {vessel.name}. I have not sent it: you can copy it or open it in your mail.")
    return {"drafted": True, "subject": m.subject, "sent": False}


# ------------------------------------------------------------------------------------------------ measurements, files, vessels


@tool("add_measurement", "Proposes to add a measurement dictated or typed. Needs confirmation. Values: sfoc, pmax, pcomp, pscav (bar absolute), t_exh, t_before_tc, t_after_tc, tc_speed, dp_cooler, dp_filter, backpressure, t_air, t_water, lcv.", _p(
    ("load", "values"), vessel=VESSEL, load={"type": "number", "description": "Fraction of maximum power, 0-1"}, values={"type": "object", "additionalProperties": {"type": "number"}},
), writes=True, no_duplicates=True)
def _add_measurement(c, a):
    vessel = vessel_of(c, a)
    known = {k: v for k, v in a["values"].items() if k in views.QUANTITIES or k in views.AMBIENT}
    if len(known) < 2:
        raise Refused(missing("values", question="I need at least two values, for example consumption and peak pressure."))
    if not 0.1 <= a["load"] <= 1.15:
        raise Refused(refusal("invalid", "The load must be between 10% and 115%."))
    rows = _rows(("Vessel", vessel.name), ("Load", f"{a['load'] * 100:.0f}%")) + [{"name": views.QUANTITIES[k].name if k in views.QUANTITIES else views.AMBIENT[k][0], "value": f"{v:.1f}"} for k, v in known.items()]
    return _proposal(c, a, "add_measurement", f"New measurement for {vessel.name}", "measurement", vessel.id, {"vessel_id": vessel.id, "load": a["load"], "values": known}, vessel_id=vessel.id, details=rows)


@tool("import_file", "Proposes to import the measurements from a file attached to the chat. Needs confirmation.", _p(file_id={"type": "string"}, vessel=VESSEL), writes=True, no_duplicates=True)
def _import(c, a):
    ids = [x["id"] for x in c.attachments]
    f = c.db.get(models.ImportedFile, a.get("file_id") or (ids[-1] if ids else ""))
    if f is None and not a.get("file_id"):
        f = c.db.query(models.ImportedFile).filter_by(chat_id=c.chat_id, status="read").order_by(models.ImportedFile.created_at.desc()).first()
    if f is None or f.chat_id != c.chat_id:
        raise Refused(missing("file", question="Attach the file with the paperclip: I read CSV and Excel."))
    vessel = vessel_of(c, a) if a.get("vessel") else importer.vessel_of(c.db, f) or vessel_of(c, a)
    state_svc.set_vessel(c.state, vessel.id, vessel.name)
    x = f.content
    rows = _rows(("File", f.file_name), ("Vessel", vessel.name), ("Measurements", len(x["measurements"])), ("Columns recognised", len(x["columns"])),
                 ("Columns ignored", ", ".join(x["ignored"][:6]) or "none"), ("Conversions", ", ".join(x["notes"])))
    return _proposal(c, a, "import_file", f"Import {f.file_name} into {vessel.name}", "file", f.id, {"file_id": f.id, "vessel_id": vessel.id}, vessel_id=vessel.id, details=rows) | {
        "vessel": vessel.name, "measurements": len(x["measurements"]), "columns": len(x["columns"]), "ignored": x["ignored"], "conversions": x["notes"]}


@tool("create_vessel", "Proposes to add a vessel. Name and maximum engine power are enough; the rest can be completed later. Needs confirmation.", _p(
    ("name",), name={"type": "string"}, power_kw={"type": "number"}, rpm={"type": "number"}, cylinders={"type": "integer"}, type={"type": "string"}, maker={"type": "string"},
    model={"type": "string"}, control={"type": "string", "enum": ["electronic", "camshaft"]}, fuel={"type": "string", "enum": list(FUELS)}, sfoc={"type": "number"},
), writes=True, no_duplicates=True)
def _create_vessel(c, a):
    if not a.get("power_kw"):
        raise Refused(missing("power_kw", question=f"What is the maximum power of {a['name']}'s engine, in kW?"))
    data = {k: v for k, v in a.items() if k != "_key"}
    if any(v.name.casefold() == a["name"].strip().casefold() for v in c.db.query(models.Vessel).all()):
        raise Refused(refusal("duplicate", f"There is already a vessel called {a['name']}."))
    rows = _rows(("Name", a["name"]), ("Power", f"{a['power_kw']:,.0f} kW"), ("RPM", a.get("rpm")), ("Cylinders", a.get("cylinders") or 6),
                 ("Engine", " ".join(filter(None, [a.get("maker"), a.get("model")]))), ("Fuel", a.get("fuel") or "VLSFO"), ("Shop test", "typical curve, to be replaced with the real one"))
    return _proposal(c, a, "create_vessel", f"Add the vessel {a['name']}", "vessel", a["name"], {"data": data}, details=rows)


@tool("update_vessel", "Proposes to change a vessel's data (name, fuel, sea days per year, share of European voyages 0-1, Chief Engineer, notes). Needs confirmation.", _p(("changes",), vessel=VESSEL, changes={"type": "object"}), writes=True)
def _update_vessel(c, a):
    vessel = vessel_of(c, a)
    changes = {k: v for k, v in a["changes"].items() if k in mutations.VESSEL_FIELDS}
    if not changes:
        raise Refused(missing("changes", question=f"What should I change about {vessel.name}?"))
    before = {k: getattr(vessel, k) for k in changes}
    names = {"eu_share": "Share of European voyages", "sea_days_per_year": "Sea days per year", "chief_engineer": "Chief Engineer"}
    rows = [{"name": names.get(k, k.replace("_", " ").capitalize()), "value": f"{before[k] if before[k] not in (None, '') else '—'} → {v}"} for k, v in changes.items()]
    return _proposal(c, a, "update_vessel", f"Update {vessel.name}", "vessel", vessel.id, {"changes": changes, "before": before}, vessel_id=vessel.id, details=rows)


@tool("update_engine_limits", "Proposes to change engine data or limits: pmax, pressure_rise, t_before_tc, tc_speed, nox, nox_tier, technical_file_bounds {setting: [min, max]}, technical_file_verified, current_adjustments. Needs confirmation.", _p(("changes",), vessel=VESSEL, changes={"type": "object"}), writes=True)
def _update_engine(c, a):
    vessel = vessel_of(c, a)
    changes = a.get("changes") or {}
    if not changes:
        raise Refused(missing("changes", question=f"Which engine data of {vessel.name} should I change?"))
    try:
        mutations.engine_changes(vessel, changes)
    except HTTPException as exc:
        raise Refused(refusal("invalid", http_message(exc) or "These values are not possible.")) from None
    rows = [{"name": k.replace("_", " ").capitalize(), "value": str(v)} for k, v in changes.items()]
    return _proposal(c, a, "update_engine_limits", f"Update engine data of {vessel.name}", "vessel", vessel.id, {"changes": changes}, vessel_id=vessel.id, details=rows)


@tool("delete_vessel", "Proposes to delete a vessel with all its data. Needs confirmation and cannot be undone.", _p(("vessel",), vessel=VESSEL), writes=True)
def _delete_vessel(c, a):
    vessel = vessel_of(c, a)
    n = c.db.query(models.Measurement).filter_by(vessel_id=vessel.id).count()
    return _proposal(c, a, "delete_vessel", f"Delete {vessel.name}", "vessel", vessel.id, {}, vessel_id=vessel.id,
                     details=_rows(("Vessel", vessel.name), ("You will lose", f"{n} measurements, diagnoses, interventions and reports"), ("Warning", "this cannot be undone")))


# ------------------------------------------------------------------------------------------------------------------ memory


@tool("remember", "Saves something the person explicitly asks to remember. `is_name` true if they are saying what they want to be called.", _p(("text",), text={"type": "string"}, vessel=VESSEL, is_name={"type": "boolean"}), writes=True, no_duplicates=True)
def _remember(c, a):
    vessel = vessel_of(c, a) if a.get("vessel") else None
    text = a["text"].strip()
    previous = None
    if a.get("is_name"):
        u = c.db.get(models.User, c.user_id)
        previous, u.name = u.name, text[:80]
        r, new = memories.create(c.db, c.user_id, f"Is called {text}", key=memories.NAME_KEY)
    else:
        r, new = memories.create(c.db, c.user_id, text, vessel_id=vessel.id if vessel else None)
    if not new:
        raise Refused(refusal("duplicate", "I already remembered that."))
    _done(c, a, "remember", r.text, "memory", r.id, params={"name_before": previous}, confirmation=f"Nice to meet you, {text}! I will remember." if a.get("is_name") else "All right, I will remember that.")
    return {"saved": True, "memory_id": r.id}


@tool("forget", "Proposes to delete a memory. Needs confirmation.", _p(memory_id={"type": "string"}), writes=True)
def _forget(c, a):
    r = c.db.get(models.Memory, a.get("memory_id") or "")
    if r is None or r.user_id != c.user_id:
        everything = memories.for_context(c.db, c.user_id)
        raise Refused(missing("memory", question="Which memory should I delete?" if everything else "I have no saved memories.", memories=everything))
    return _proposal(c, a, "forget", f"Forget: {r.text}", "memory", r.id, {})


# ------------------------------------------------------------------------------------------------------- decide and undo


@tool("decide_proposal", "Confirms or rejects a proposal shown in the last message, when the person answers in words. Only if the person clearly said yes or no.", _p(("action_id", "decision"), action_id={"type": "string"}, decision={"type": "string", "enum": ["confirm", "reject"]}), writes=True)
def _decide(c, a):
    open_ = {r.id for r in actions.open_proposals(c.db, c.chat_id, c.user_id)}
    if a["action_id"] not in open_:
        raise Refused(refusal("unavailable", "This proposal is not one of those just shown: use its button."))
    if a["decision"] == "confirm" and actions.is_rejection(c.message):
        raise Refused(refusal("invalid", "The person said no."))
    f = actions.confirm if a["decision"] == "confirm" else actions.reject
    try:
        r = f(c.db, a["action_id"], c.user_id, actions.TEXT)
    except HTTPException as exc:  # returned, not raised: the proposal stays marked as no longer valid
        return refusal("unavailable", http_message(exc) or "That proposal no longer holds.")
    c.actions.append(actions.card(r))
    c.confirmations.append(r.result_detail or "")
    return {"status": r.status, "kind": r.kind, "vessel_id": r.vessel_id, "outcome": r.result_detail}


@tool("undo_action", "Undoes an action just taken (within 24 hours). Without an id it undoes the last one that can be undone.", _p(action_id={"type": "string"}), writes=True)
def _undo(c, a):
    action_id = a.get("action_id")
    if not action_id:
        last = next((x for x in actions.recent_in_chat(c.db, c.chat_id, c.user_id, 12) if x["undoable"]), None)
        if last is None:
            raise Refused(refusal("unavailable", "There is nothing to undo."))
        action_id = last["action_id"]
    r = actions.undo(c.db, action_id, c.user_id, actions.TEXT)
    c.actions.append(actions.card(r))
    c.confirmations.append(f"{r.label}: undone, everything is as before.")
    return {"undone": True, "description": r.label}
