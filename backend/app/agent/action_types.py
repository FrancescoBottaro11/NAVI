"""The policy in a single table: what happens at once with "Undo" and what waits for a person's "yes"."""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app import clock, models
from app.agent import memories
from app.agent.actions import CONFIRM, RUN_WITH_UNDO, ActionType, Violation
from app.errors import http_error
from app.services import analysis, importer, mutations, optimization
from app.services.views import fault_name


def _vessel(db: Session, r: models.Action) -> models.Vessel:
    return mutations.vessel_or_404(db, r.vessel_id or r.ref_id)


# -------------------------------------------------------------------------------------------------------------------- undo


def _undo_intervention(db, r):
    i = db.get(models.Intervention, r.ref_id)
    if i is None:
        raise http_error(404, "not_found", "The intervention is already gone.")
    if i.version != 1:
        raise http_error(409, "changed", "The intervention was changed afterwards: delete it from the Interventions page.")
    d = db.get(models.Diagnosis, r.params.get("diagnosis_id") or "")
    if d is not None and d.status == "in_progress" and r.params.get("diagnosis_status"):
        d.status = r.params["diagnosis_status"]
    db.delete(i)


def _undo_update(db, r):
    i = db.get(models.Intervention, r.ref_id)
    if i is None:
        raise http_error(404, "not_found", "The intervention no longer exists.")
    vessel = db.get(models.Vessel, i.vessel_id)
    if (snap := r.params.get("snapshot")) is not None:
        M = models.Measurement
        newer = db.query(M).filter(M.vessel_id == vessel.id, M.id.not_in(snap["measurements"]), M.source != "test").first()
        if newer is not None:
            raise http_error(409, "changed", "A new measurement has arrived meanwhile: I can no longer go back.")
        mutations.restore(db, vessel, snap)
        i.completed_at = None
    for k, v in r.params["before"].items():
        setattr(i, k, date.fromisoformat(v) if k == "due_date" and v else v)
    i.version += 1


def _undo_diagnosis(db, r):
    d = db.get(models.Diagnosis, r.ref_id)
    if d is None:
        raise http_error(404, "not_found", "The problem no longer exists.")
    d.status, d.note = r.params["before"]["status"], r.params["before"]["note"]
    d.closed_at = None if d.status in analysis.ACTIVE else d.closed_at


def _undo_price(db, r):
    mutations.set_price(db, r.ref_id, r.params["before"])
    when = db.get(models.Setting, "price_date")
    if when is not None:
        when.value = {"v": r.params["date"]}


def _remove(model):
    def f(db, r):
        x = db.get(model, r.ref_id)
        if x is not None:
            db.delete(x)
    return f


def _undo_memory(db, r):
    if r.params.get("name_before") is not None:
        db.get(models.User, r.user_id).name = r.params["name_before"]
    x = db.get(models.Memory, r.ref_id)
    if x is not None:
        db.delete(x)


# ----------------------------------------------------------------------------------------------------------------- confirm


def _apply(db, r):
    o = db.get(models.Optimization, r.params["optimization_id"])
    o, m = optimization.apply(db, o)
    vessel = _vessel(db, r)
    if m is None:
        return f"I have recorded the new setting of {vessel.name}. The saving is confirmed by the next measurement."
    if o.status == "verified" and (o.verified_saving_g_kwh or 0) >= analysis.MIN_SAVING:
        if ((o.chart or {}).get("verification") or {}).get("status") != "confirmed":
            return f"Setting applied to {vessel.name}. The simulated check measurement shows {o.verified_saving_g_kwh:.1f} g/kWh less: the saving is provisional until a second measurement confirms it."
        return f"Setting applied to {vessel.name}. The simulated check measurement confirms {o.verified_saving_g_kwh:.1f} g/kWh less: the saving is now in the account."
    return f"Setting applied to {vessel.name}. The simulated check measurement is not yet enough to confirm the saving: another measurement is needed."


def check_apply(db, r):
    o, vessel = db.get(models.Optimization, r.params["optimization_id"]), db.get(models.Vessel, r.vessel_id)
    if o is None or vessel is None:
        return Violation("not_found", "The setting or the vessel no longer exists.")
    if o.status in ("applied", "verified"):
        return Violation("duplicate", "This setting has already been applied.")
    now = {k: float(v) for k, v in (vessel.engine.adjustments or {}).items() if v}
    if now != {k: float(v) for k, v in r.params["baseline"].items() if v}:
        return Violation("changed", "The engine settings have changed meanwhile: the calculation must be redone.")
    newer = db.query(models.Measurement).filter(models.Measurement.vessel_id == vessel.id, models.Measurement.taken_at > o.created_at).first()
    return Violation("changed", "A more recent measurement has arrived: the calculation must be redone.") if newer else None


def _add_measurement(db, r):
    vessel, p = _vessel(db, r), r.params
    v, load = importer.complete(vessel.engine, {"values": {**p["values"], "load": p["load"]}})
    now = clock.now_utc()
    m = models.Measurement(id=analysis.new_id("mis"), vessel_id=vessel.id, taken_at=now, source="manual", load=load, values=v, cylinders=[], adjustments=dict(vessel.engine.adjustments or {}), created_at=now)
    db.add(m)
    db.flush()
    found = analysis.record(db, vessel, m)
    return f"Measurement added to {vessel.name}. " + ("It shows: " + ", ".join(fault_name(d).lower() for d in found) + "." if found else "No problems found.")


def _import(db, r):
    f = db.get(models.ImportedFile, r.params["file_id"])
    result = importer.import_file(db, f, mutations.vessel_or_404(db, r.params["vessel_id"]))
    if not result["created"] and not result["skipped"]:
        raise http_error(422, "nothing", result["outcome"] + ".")
    return result["outcome"] + "."


def _create_vessel(db, r):
    v = mutations.create_vessel(db, r.params["data"])
    r.vessel_id = v.id
    return f"I have added {v.name}. To start, upload a measurement from the Data page, or attach it here."


def _update_vessel(db, r):
    v = _vessel(db, r)
    mutations.update_vessel(db, v, r.params["changes"])
    return f"I have updated {v.name}."


def _update_engine(db, r):
    v = _vessel(db, r)
    mutations.update_engine(db, v, r.params["changes"])
    return f"I have updated the engine data of {v.name}."


def _check_update(db, r):
    v = db.get(models.Vessel, r.vessel_id or "")
    if v is None:
        return Violation("not_found", "The vessel no longer exists.")
    changed = any(getattr(v, k) != x for k, x in r.params["before"].items())
    return Violation("changed", "The vessel data have changed meanwhile: ask me again.") if changed else None


def _delete_vessel(db, r):
    v = _vessel(db, r)
    name = v.name
    mutations.delete_vessel(db, v)
    return f"I have deleted {name} with all its data."


def _delete_intervention(db, r):
    i = mutations.intervention_or_404(db, r.ref_id)
    title, d = i.title, db.get(models.Diagnosis, i.diagnosis_id or "")
    if d is not None and d.status == "in_progress":
        d.status = "open"
    db.delete(i)
    return f"I have deleted “{title}”."


def _check_intervention(db, r):
    i = db.get(models.Intervention, r.ref_id)
    if i is None:
        return Violation("not_found", "The intervention no longer exists.")
    return Violation("changed", "The intervention changed meanwhile: ask me again.") if i.version != r.params["version"] else None


def _forget(db, r):
    memories.delete(db, r.ref_id, r.user_id)
    return "I have forgotten it."


TYPES: dict[str, ActionType] = {
    "create_intervention": ActionType(RUN_WITH_UNDO, "Intervention created", ("interventions", "diagnoses"), undo=_undo_intervention, undone="Intervention removed."),
    "update_intervention": ActionType(RUN_WITH_UNDO, "Intervention updated", ("interventions", "diagnoses", "fleet"), undo=_undo_update),
    "update_diagnosis": ActionType(RUN_WITH_UNDO, "Problem updated", ("diagnoses", "fleet"), undo=_undo_diagnosis),
    "set_price": ActionType(RUN_WITH_UNDO, "Price updated", ("settings", "fleet", "diagnoses"), undo=_undo_price, undone="The previous price is back."),
    "create_report": ActionType(RUN_WITH_UNDO, "Report created", ("reports",), undo=_remove(models.Report), undone="Report deleted."),
    "draft_message": ActionType(RUN_WITH_UNDO, "Message ready", ("messages",), undo=_remove(models.VesselMessage), undone="Draft deleted."),
    "remember": ActionType(RUN_WITH_UNDO, "Memory saved", ("memories",), undo=_undo_memory, undone="I have forgotten it."),
    "apply_adjustment": ActionType(CONFIRM, "Apply the setting", ("optimize", "fleet", "diagnoses"), run=_apply, preconditions=(check_apply,), supersedable=True),
    "add_measurement": ActionType(CONFIRM, "Add the measurement", ("data", "fleet", "diagnoses"), run=_add_measurement, supersedable=True),
    "import_file": ActionType(CONFIRM, "Import the file", ("data", "fleet", "diagnoses"), run=_import, supersedable=True),
    "create_vessel": ActionType(CONFIRM, "Add the vessel", ("fleet",), run=_create_vessel, supersedable=True),
    "update_vessel": ActionType(CONFIRM, "Update the vessel", ("fleet",), run=_update_vessel, preconditions=(_check_update,), supersedable=True),
    "update_engine_limits": ActionType(CONFIRM, "Update the engine data", ("fleet",), run=_update_engine, supersedable=True),
    "delete_vessel": ActionType(CONFIRM, "Delete the vessel", ("fleet", "diagnoses", "interventions", "reports"), run=_delete_vessel),
    "delete_intervention": ActionType(CONFIRM, "Delete the intervention", ("interventions", "diagnoses"), run=_delete_intervention, preconditions=(_check_intervention,)),
    "forget": ActionType(CONFIRM, "Forget", ("memories",), run=_forget),
}
