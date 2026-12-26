"""Fleet, vessels, diagnoses, settings and interventions. Pages use the same services as the chat."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models
from app.agent.action_types import check_apply
from app.db import get_db
from app.errors import http_error
from app.physics import costs
from app.services import importer, mutations, optimization, views

router = APIRouter()


@router.get("/fleet")
def fleet(db: Session = Depends(get_db)):
    return {**views.fleet(db), "savings": views.savings(db)}


class NewVessel(BaseModel):
    name: str = Field(max_length=80)
    power_kw: float
    rpm: float | None = None
    cylinders: int | None = None
    type: str | None = Field(default=None, max_length=40)
    year: int | None = None
    dwt: int | None = None
    maker: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=60)
    control: Literal["electronic", "camshaft"] = "electronic"
    fuel: str = "VLSFO"
    sfoc: float | None = Field(default=None, ge=120, le=260)
    pmax: float | None = Field(default=None, ge=60, le=260)
    tc_speed: float | None = Field(default=None, ge=3000, le=60000)
    sea_days_per_year: int | None = None
    eu_share: float | None = None
    chief_engineer: str | None = Field(default=None, max_length=80)


@router.post("/vessels")
def create_vessel(d: NewVessel, db: Session = Depends(get_db)):
    v = mutations.create_vessel(db, d.model_dump(exclude_none=True))
    db.commit()
    return views.detail(db, v)


@router.get("/vessels/{vessel_id}")
def vessel(vessel_id: str, db: Session = Depends(get_db)):
    return views.detail(db, mutations.vessel_or_404(db, vessel_id))


@router.patch("/vessels/{vessel_id}")
def update_vessel(vessel_id: str, d: dict, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, vessel_id)
    mutations.update_vessel(db, v, d)
    db.commit()
    return views.detail(db, v)


@router.patch("/vessels/{vessel_id}/engine")
def update_engine(vessel_id: str, d: dict, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, vessel_id)
    mutations.update_engine(db, v, d)
    db.commit()
    return views.detail(db, v)


@router.post("/vessels/{vessel_id}/measurements", status_code=201)
def add_measurement(vessel_id: str, d: dict, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, vessel_id)
    m = mutations.add_measurement(db, v, d)
    db.commit()
    return views.measurement_dict(m)


@router.patch("/vessels/{vessel_id}/measurements/{measurement_id}")
def flag_measurement(vessel_id: str, measurement_id: str, d: dict, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, vessel_id)
    m = mutations.measurement_or_404(db, v, measurement_id)
    mutations.flag_measurement(db, v, m, bool(d.get("flagged_unreliable")), str(d.get("flag_reason") or ""))
    db.commit()
    return views.measurement_dict(m)


@router.delete("/vessels/{vessel_id}/measurements/{measurement_id}", status_code=204)
def delete_measurement(vessel_id: str, measurement_id: str, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, vessel_id)
    mutations.delete_measurement(db, v, mutations.measurement_or_404(db, v, measurement_id))
    db.commit()


@router.delete("/vessels/{vessel_id}", status_code=204)
def delete_vessel(vessel_id: str, db: Session = Depends(get_db)):
    mutations.delete_vessel(db, mutations.vessel_or_404(db, vessel_id))
    db.commit()


@router.get("/vessels/{vessel_id}/trend")
def trend(vessel_id: str, quantity: str = "sfoc", months: int = Query(12, ge=1, le=36), db: Session = Depends(get_db)):
    if quantity not in views.TRENDS:
        raise http_error(422, "quantity", "This quantity does not exist.")
    return views.trend(db, mutations.vessel_or_404(db, vessel_id), quantity, months)


@router.get("/vessels/{vessel_id}/curve")
def curve(vessel_id: str, quantity: str = "sfoc", db: Session = Depends(get_db)):
    if quantity not in views.QUANTITIES:
        raise http_error(422, "quantity", "This quantity does not exist.")
    return views.curve(db, mutations.vessel_or_404(db, vessel_id), quantity)


@router.get("/vessels/{vessel_id}/measurements")
def measurements(vessel_id: str, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, vessel_id)
    M = models.Measurement
    return [views.measurement_dict(m) for m in db.query(M).filter_by(vessel_id=v.id).order_by(M.taken_at.desc()).limit(100).all()]


@router.get("/vessels/{vessel_id}/measurements.csv")
def measurements_csv(vessel_id: str, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, vessel_id)
    M = models.Measurement
    rows = db.query(M).filter_by(vessel_id=v.id).order_by(M.taken_at).all()
    text = importer.to_csv(v, [{"at": m.taken_at, "load": m.load, "values": m.values, "cylinders": m.cylinders} for m in rows])
    name = "".join(c if c.isascii() and c.isalnum() else "-" for c in v.name.lower())
    return Response("\ufeff" + text, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="measurements-{name}.csv"'})


# --------------------------------------------------------------------------------------------------------------- diagnoses


@router.get("/diagnoses")
def diagnoses(closed: bool = False, db: Session = Depends(get_db)):
    states = ("resolved", "dismissed") if closed else views.ACTIVE
    rows = [views.diagnosis_dict(db, d) for d in db.query(models.Diagnosis).filter(models.Diagnosis.status.in_(states)).all()]
    if closed:
        return sorted(rows, key=lambda d: d["closed_at"] or "", reverse=True)[:30]
    return sorted(rows, key=lambda d: (d["family"] != "measurement", -d["cost"]["usd_day"]))


class DiagnosisStatus(BaseModel):
    status: str
    note: str = Field(default="", max_length=500)


@router.patch("/diagnoses/{diagnosis_id}")
def mark(diagnosis_id: str, d: DiagnosisStatus, db: Session = Depends(get_db)):
    x = db.get(models.Diagnosis, diagnosis_id)
    if x is None:
        raise http_error(404, "not_found", "This problem no longer exists.")
    mutations.mark_diagnosis(db, x, d.status, d.note)
    db.commit()
    return views.diagnosis_dict(db, x)


# ------------------------------------------------------------------------------------------------------------- adjustments


class LoadRequest(BaseModel):
    load: float | None = Field(default=None, ge=0.35, le=0.95)


class SimulateRequest(LoadRequest):
    adjustments: dict[str, float]


def _optimization(db: Session, o: models.Optimization) -> dict:
    d = views.optimization_dict(db, o)
    O = models.Optimization
    latest = db.query(O.id).filter_by(vessel_id=o.vessel_id).order_by(O.created_at.desc()).first()
    trial = d["chart"].get("next_trial")
    return {**d, "steps": optimization.engineer_sheet(d) if d["changes"] else [], "trial_steps": optimization.engineer_sheet({"load": o.load, "adjustments": trial["moves"]}) if trial else [], "latest": latest[0] == o.id}


@router.get("/optimizations")
def optimizations(vessel_id: str | None = None, db: Session = Depends(get_db)):
    O = models.Optimization
    q = db.query(O)
    rows = (q.filter_by(vessel_id=vessel_id) if vessel_id else q).order_by(O.created_at.desc()).limit(20).all()
    return [_optimization(db, o) for o in rows]


@router.post("/vessels/{vessel_id}/optimize")
def optimize(vessel_id: str, d: LoadRequest, db: Session = Depends(get_db)):
    o = optimization.calculate(db, mutations.vessel_or_404(db, vessel_id), d.load)
    db.commit()
    return _optimization(db, o)


@router.post("/vessels/{vessel_id}/simulate")
def simulate(vessel_id: str, d: SimulateRequest, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, vessel_id)
    r = optimization.simulate(db, v, d.adjustments, d.load)
    cost = costs.waste_cost(r["delta_g_kwh"], v.engine.mcr_kw * r["load"], v.fuel, v.eu_share, v.sea_days_per_year, views.prices(db), costs.lng_cycle_of(v.engine))
    return {**r, "cost": {k: round(x, 2 if k == "t_day" else 0) for k, x in cost.items()}}


@router.post("/optimizations/{optimization_id}/apply")
def apply(optimization_id: str, db: Session = Depends(get_db)):
    o = db.get(models.Optimization, optimization_id)
    if o is None:
        raise http_error(404, "not_found", "This optimization no longer exists.")
    probe = models.Action(params={"optimization_id": o.id, "baseline": o.baseline}, vessel_id=o.vessel_id)
    if (v := check_apply(db, probe)) is not None:
        raise http_error(409, v.code, v.message)
    optimization.apply(db, o)
    db.commit()
    return _optimization(db, o)


# ----------------------------------------------------------------------------------------------------------- interventions


class NewIntervention(BaseModel):
    vessel_id: str
    diagnosis_id: str | None = None
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=2000)
    priority: str | None = None
    location: str | None = None
    due_date: date | None = None


class InterventionChange(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: str | None = None
    priority: str | None = None
    location: str | None = None
    due_date: date | None = None


@router.get("/interventions")
def interventions(vessel_id: str | None = None, db: Session = Depends(get_db)):
    return views.interventions(db, vessel_id)


@router.post("/interventions")
def create_intervention(d: NewIntervention, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, d.vessel_id)
    dia = db.get(models.Diagnosis, d.diagnosis_id) if d.diagnosis_id else None
    if d.diagnosis_id and (dia is None or dia.vessel_id != v.id):
        raise http_error(404, "not_found", "This problem no longer exists.")
    I = models.Intervention
    if dia is not None and db.query(I).filter(I.diagnosis_id == dia.id, I.status != "done").first():
        raise http_error(409, "duplicate", "There is already an open intervention for this problem.")
    i = mutations.create_intervention(db, v, diagnosis=dia, title=d.title, description=d.description, priority=d.priority, location=d.location, due_date=d.due_date)
    db.commit()
    return views.intervention_dict(db, i)


@router.patch("/interventions/{intervention_id}")
def change_intervention(intervention_id: str, d: InterventionChange, db: Session = Depends(get_db)):
    i = mutations.intervention_or_404(db, intervention_id)
    outcome = mutations.update_intervention(db, i, d.model_dump(exclude_unset=True))
    db.commit()
    return {**views.intervention_dict(db, i), "outcome": outcome}


@router.delete("/interventions/{intervention_id}", status_code=204)
def delete_intervention(intervention_id: str, db: Session = Depends(get_db)):
    i = mutations.intervention_or_404(db, intervention_id)
    d = db.get(models.Diagnosis, i.diagnosis_id or "")
    if d is not None and d.status == "in_progress":
        d.status = "open"
    db.delete(i)
    db.commit()
