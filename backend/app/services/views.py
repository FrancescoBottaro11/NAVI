"""How data is shown, the same for pages and chat: one number for each thing, calculated in one place."""

from __future__ import annotations

import statistics
from datetime import timedelta

from sqlalchemy.orm import Session

from app import clock, models
from app.data.faults import CARDS
from app.physics import costs, diagnostics
from app.physics.channels import AMBIENT, CHANNELS, QUANTITIES
from app.physics.curves import ShopCurve
from app.physics.twin import bounds, levers
from app.services import analysis

ACTIVE = analysis.ACTIVE
FUEL_NAMES = {"VLSFO": "very low sulphur fuel oil (VLSFO)", "HSFO": "high sulphur fuel oil (HSFO) with scrubber", "MGO": "marine gas oil (MGO)", "LNG": "liquefied natural gas (LNG)"}
_WASTE_KEYS = ("t_day", "usd_day", "usd_year", "t_year", "co2_t_year")


def prices(db: Session) -> dict:
    return {**costs.DEFAULTS, **{r.key: r.value.get("v") for r in db.query(models.Setting).all()}}


def latest_measurement(db: Session, vessel_id: str) -> models.Measurement | None:
    return db.query(models.Measurement).filter_by(vessel_id=vessel_id).order_by(models.Measurement.taken_at.desc()).first()


def active_diagnoses(db: Session, vessel_id: str | None = None) -> list[models.Diagnosis]:
    q = db.query(models.Diagnosis).filter(models.Diagnosis.status.in_(ACTIVE))
    return (q.filter_by(vessel_id=vessel_id) if vessel_id else q).order_by(models.Diagnosis.cost_g_kwh.desc()).all()


def _cycle(vessel: models.Vessel) -> str:
    return costs.lng_cycle_of(vessel.engine)


def cost_per_tonne(vessel: models.Vessel, p: dict) -> float:
    return costs.cost_per_tonne(vessel.fuel, vessel.eu_share, p, lng_cycle=_cycle(vessel))


def aux_fuel_pct(vessel: models.Vessel) -> float:
    v = vessel.engine.limits.get("aux_fuel_pct")
    return costs.AUX_FUEL_PCT if v is None else float(v)


def _rating(vessel: models.Vessel, rows: list) -> tuple[dict | None, str | None]:
    """The estimated CII and the note that says what it rests on."""
    if vessel.type not in costs.CII_TYPES:
        return None, f"CII reference line not defined for vessel type '{vessel.type.replace('_', ' ')}'."
    if not vessel.dwt or len(rows) <= 30:
        return None, "A CII estimate needs the deadweight." if not vessel.dwt else f"CII estimate requires ≥ 30 noon-report days (currently {len(rows)})."
    aux, assumed = aux_fuel_pct(vessel), [r for r in rows if r.total_fuel_t is None]
    fuel_t = sum(r.total_fuel_t if r.total_fuel_t is not None else r.consumption_t * (1 + aux / 100) for r in rows)
    rating = costs.cii(vessel.type, vessel.dwt, vessel.fuel, fuel_t, sum(r.miles for r in rows), clock.today().year)
    note = f"Includes {aux:g}% assumed auxiliary and boiler fuel; edit it in the vessel data or give total vessel fuel in the noon reports." if assumed else "Based on the total vessel fuel in the noon reports."
    return rating, note


def _waste(vessel: models.Vessel, g: float, power: float, p: dict) -> dict:
    return costs.waste_cost(g, power, vessel.fuel, vessel.eu_share, vessel.sea_days_per_year, p, _cycle(vessel))


def _waste_t(vessel: models.Vessel, t_day: float, p: dict) -> dict:
    usd = t_day * cost_per_tonne(vessel, p)
    days = vessel.sea_days_per_year
    return {"t_day": t_day, "usd_day": usd, "usd_year": usd * days, "t_year": t_day * days, "co2_t_year": t_day * days * costs.CO2[vessel.fuel]}


def _rounded(s: dict) -> dict:
    return {k: round(v, 2 if k == "t_day" else 0) for k, v in s.items()}


def _with_range(mid: dict, low: dict, high: dict) -> dict:
    """The cost with its 90% range, from the noise of the consumption measurement (or the spread of the hull slip)."""
    return {**_rounded(mid), "usd_day_low": round(low["usd_day"]), "usd_day_high": round(high["usd_day"])}


def _noise_range(vessel: models.Vessel, g: float, power: float, p: dict, sigmas: float = 1.0) -> tuple[dict, dict]:
    spread = costs.COST_Z * QUANTITIES["sfoc"].sigma * sigmas
    return _waste(vessel, max(g - spread, 0.0) if g else 0.0, power, p), _waste(vessel, g + spread if g else 0.0, power, p)


def fault_name(d: models.Diagnosis) -> str:
    return CARDS[d.fault].name + (f" (cylinder {d.cylinder})" if d.cylinder else "")


def diagnosis_dict(db: Session, d: models.Diagnosis, vessel: models.Vessel | None = None, p: dict | None = None) -> dict:
    vessel, p = vessel or db.get(models.Vessel, d.vessel_id), p or prices(db)
    s = CARDS[d.fault]
    m = db.get(models.Measurement, d.measurement_id) if d.measurement_id else latest_measurement(db, vessel.id)
    load = m.load if m else 0.7
    if d.fault == "fouled_hull":
        low, high = analysis.slip_range(db, vessel.id, d.intensity)
        mid, lo, hi = (_waste_t(vessel, analysis.hull_cost(vessel, x, load), p) for x in (d.intensity, low, high))
    else:
        mid = _waste(vessel, d.cost_g_kwh, vessel.engine.mcr_kw * load, p)
        lo, hi = _noise_range(vessel, d.cost_g_kwh, vessel.engine.mcr_kw * load, p)
    cost = _with_range(mid, lo, hi)
    jobs = db.query(models.Intervention).filter_by(diagnosis_id=d.id).all()
    return {
        "id": d.id, "vessel_id": vessel.id, "vessel": vessel.name, "fault": d.fault, "name": fault_name(d), "cylinder": d.cylinder, "family": s.family, "confidence": d.confidence,
        "severity": d.severity, "status": d.status, "g_kwh": d.cost_g_kwh, "cost": cost,
        "match": diagnostics.match_tier(d.confidence), "plain": s.plain, "why_fuel": s.why_fuel, "check": s.check,
        "remedy": s.remedy, "location": s.location, "duration": s.duration, "urgency": s.urgency, "adjustable": s.adjustable, "evidence": d.evidence, "note": d.note,
        "opened_at": d.opened_at.isoformat(), "closed_at": d.closed_at.isoformat() if d.closed_at else None,
        "interventions": [{"id": i.id, "title": i.title, "status": i.status} for i in jobs],
    }


def health(m: models.Measurement | None, active: list[models.Diagnosis]) -> str:
    if m is None:
        return "no_data"
    if not m.analysis.get("reliable", True):
        return "data"
    if any(d.severity == "high" for d in active):
        return "alarm"
    return "warning" if active else "ok"


def summary(db: Session, vessel: models.Vessel, p: dict | None = None) -> dict:
    p = p or prices(db)
    engine, m = vessel.engine, latest_measurement(db, vessel.id)
    active = active_diagnoses(db, vessel.id)
    load = m.load if m else 0.7
    hull = next((d for d in active if d.fault == "fouled_hull"), None)
    engine_waste = _waste(vessel, (m.analysis.get("excess_g") or 0) if m else 0, engine.mcr_kw * load, p)
    hull_waste = _waste_t(vessel, analysis.hull_cost(vessel, hull.intensity, load) if hull else 0, p)
    total = {k: engine_waste[k] + hull_waste[k] for k in _WASTE_KEYS}
    low, high = _noise_range(vessel, (m.analysis.get("excess_g") or 0) if m else 0, engine.mcr_kw * load, p)
    hull_low, hull_high = hull_waste, hull_waste
    if hull:
        hull_low, hull_high = (_waste_t(vessel, analysis.hull_cost(vessel, x, load), p) for x in analysis.slip_range(db, vessel.id, hull.intensity))
    an = m.analysis if m else {}
    daily = costs.tonnes_per_day(costs.actual_g_kwh(an.get("iso", {}).get("sfoc") or 0, vessel.fuel), engine.mcr_kw * load)
    new_year = clock.today().replace(month=1, day=1)
    N = models.NoonReport
    rows = db.query(N).filter(N.vessel_id == vessel.id, N.day >= max(new_year, clock.today() - timedelta(days=365))).all()
    rating, cii_note = _rating(vessel, rows)
    return {
        "id": vessel.id, "name": vessel.name, "type": vessel.type, "year": vessel.year, "dwt": vessel.dwt, "route_name": vessel.route_name, "route": vessel.route, "progress": vessel.progress,
        "speed_knots": vessel.speed_knots, "fuel": vessel.fuel, "fuel_name": FUEL_NAMES.get(vessel.fuel, vessel.fuel), "chief_engineer": vessel.chief_engineer, "is_demo": vessel.is_demo,
        "engine": f"{engine.maker} {engine.model}", "power_kw": engine.mcr_kw, "health": health(m, active), "load": load if m else None,
        "sfoc": an.get("iso", {}).get("sfoc"), "sfoc_expected": an.get("expected", {}).get("sfoc"), "excess_g": an.get("excess_g", 0.0) if m else None, "reliable": an.get("reliable", False),
        "waste": _with_range(total, {"usd_day": low["usd_day"] + hull_low["usd_day"]}, {"usd_day": high["usd_day"] + hull_high["usd_day"]}) if total["usd_day"] else _with_range(total, total, total), "waste_engine": _rounded(engine_waste), "waste_hull": _rounded(hull_waste), "fuel_t_day": round(daily, 1),
        "cost_per_tonne": round(cost_per_tonne(vessel, p)), "last_measurement": m.taken_at.isoformat() if m else None,
        "problems": [{"id": d.id, "name": fault_name(d), "severity": d.severity, "g_kwh": d.cost_g_kwh} for d in active], "cii": rating, "cii_note": cii_note,
    }


def savings(db: Session, vessel_id: str | None = None, p: dict | None = None) -> dict:
    """The account of verified savings, from the day they started until today."""
    p = p or prices(db)
    q = db.query(models.Saving)
    rows = (q.filter_by(vessel_id=vessel_id) if vessel_id else q).order_by(models.Saving.since.desc()).all()
    items = []
    for r in rows:
        vessel = db.get(models.Vessel, r.vessel_id)
        days = (clock.today() - r.since).days * vessel.sea_days_per_year / 365
        usd = r.t_day * cost_per_tonne(vessel, p)
        items.append({"id": r.id, "vessel_id": r.vessel_id, "vessel": vessel.name, "description": r.description, "source": r.source, "g_kwh": r.g_kwh, "t_day": r.t_day, "usd_day": round(usd), "since": r.since.isoformat(),
                      "t_so_far": round(r.t_day * days, 1), "usd_so_far": round(usd * days), "simulated": vessel.is_demo,
                      "status": r.confidence_status or "confirmed", "ci_95": r.ci_95_g_kwh, "n_before": r.n_before, "n_after": r.n_after})
    return {"items": items, "usd_day": sum(v["usd_day"] for v in items), "provisional_usd_day": sum(v["usd_day"] for v in items if v["status"] == "provisional"), "usd_so_far": sum(v["usd_so_far"] for v in items), "t_so_far": round(sum(v["t_so_far"] for v in items), 1)}


def fleet(db: Session) -> dict:
    p = prices(db)
    vessels = [summary(db, v, p) for v in db.query(models.Vessel).order_by(models.Vessel.name).all()]
    vessels.sort(key=lambda v: -v["waste"]["usd_day"])
    total = lambda k: round(sum(v["waste"][k] for v in vessels), 2 if k == "t_day" else 0)
    s = savings(db, p=p)
    attributed = sum(diagnosis_dict(db, d, p=p)["cost"]["usd_day"] for d in active_diagnoses(db))
    return {
        "vessels": vessels,
        "totals": {"vessels": len(vessels), "waste": {k: total(k) for k in _WASTE_KEYS}, "fuel_t_day": round(sum(v["fuel_t_day"] for v in vessels), 1),
                   "problems": sum(len(v["problems"]) for v in vessels), "attributed_usd_day": attributed, "unexplained_usd_day": total("usd_day") - attributed, "saving_usd_day": s["usd_day"], "saving_provisional_usd_day": s["provisional_usd_day"], "saving_usd_so_far": s["usd_so_far"]},
        "is_demo": any(v["is_demo"] for v in vessels),
    }


def _quantity_status(k: str, delta: float) -> str:
    z = abs(delta) / QUANTITIES[k].sigma
    return "ok" if z < 2 else "warning" if z < 4 else "alarm"


def quantities(m: models.Measurement) -> list[dict]:
    an, out = m.analysis, []
    for k in CHANNELS:
        q = QUANTITIES[k]
        if an.get("iso", {}).get(k) is None or an.get("expected", {}).get(k) is None:
            continue
        s = an["deviations"].get(k, 0.0)
        absolute = {"tc_speed": "rpm", "fuel_index": ""}.get(k, q.unit)
        dec = 0 if k == "tc_speed" else q.decimals
        out.append({"key": k, "name": q.name, "unit": absolute, "delta_unit": q.unit, "decimals": dec, "raw": m.values.get(k), "iso": round(an["iso"][k], dec), "expected": round(an["expected"][k], dec),
                    "delta": round(s, q.decimals), "delta_decimals": q.decimals, "status": _quantity_status(k, s), "explanation": q.explanation})
    return out


def cylinders(m: models.Measurement) -> list[dict]:
    out = []
    for c in m.cylinders:
        row = {"n": c["n"]}
        for k, (warn, alarm) in {"pmax": (3, 5), "pcomp": (3, 5), "t_exh": (20, 40)}.items():
            if c.get(k) is None:
                continue
            # against the median of the other cylinders, as the diagnosis does
            others = [x[k] for x in m.cylinders if x is not c and x.get(k) is not None]
            s = c[k] - statistics.median(others) if others else 0.0
            row |= {k: c[k], f"{k}_delta": round(s, 1), f"{k}_status": "alarm" if abs(s) >= alarm else "warning" if abs(s) >= warn else "ok"}
        out.append(row)
    return out


def measurement_dict(m: models.Measurement) -> dict:
    return {"id": m.id, "vessel_id": m.vessel_id, "taken_at": m.taken_at.isoformat(), "source": m.source, "file_name": m.file_name, "load": m.load, "power_kw": m.values.get("power_kw"),
            "sfoc": m.analysis.get("iso", {}).get("sfoc"), "excess_g": m.analysis.get("excess_g"), "reliable": m.analysis.get("reliable"), "warnings": m.analysis.get("warnings", []),
            "adjustments": m.adjustments, "flagged": bool(m.flagged_unreliable), "flag_reason": m.flag_reason, "values": m.values, "cylinders": m.cylinders, "iso": m.analysis.get("iso", {}), "deviations": m.analysis.get("deviations", {}), "ambient": [{"name": n, "value": m.values[k], "unit": u} for k, (n, u) in AMBIENT.items() if m.values.get(k) is not None]}


def lever_dicts(engine: models.Engine) -> list[dict]:
    return [{"key": v.key, "name": v.name, "unit": v.unit, "min": bounds(v, engine.limits, not engine.vessel.is_demo)[0], "max": bounds(v, engine.limits, not engine.vessel.is_demo)[1], "step": v.step, "panel": [v.min, v.max], "explanation": v.explanation, "location": v.location,
             "current": float((engine.adjustments or {}).get(v.key, 0.0))} for v in levers(engine.maker, engine.control)]


def detail(db: Session, vessel: models.Vessel) -> dict:
    p, engine, m = prices(db), vessel.engine, latest_measurement(db, vessel.id)
    D = models.Diagnosis
    closed = db.query(D).filter(D.vessel_id == vessel.id, D.status.in_(("resolved", "dismissed"))).order_by(D.closed_at.desc()).limit(8).all()
    return {
        **summary(db, vessel, p), "notes": vessel.notes, "eu_share": vessel.eu_share, "sea_days_per_year": vessel.sea_days_per_year, "aux_fuel_pct": aux_fuel_pct(vessel), "lng_cycle": _cycle(vessel),
        "engine_card": {"maker": engine.maker, "model": engine.model, "cylinders": engine.cylinders, "bore_mm": engine.bore_mm, "stroke_mm": engine.stroke_mm, "mcr_kw": engine.mcr_kw, "mcr_rpm": engine.mcr_rpm,
                        "control": engine.control, "tc_model": engine.tc_model, "tc_count": engine.tc_count, "firing_order": engine.firing_order, "limits": engine.limits},
        "levers": lever_dicts(engine), "measurement": measurement_dict(m) if m else None, "quantities": quantities(m) if m else [], "cylinders": cylinders(m) if m else [],
        "rpm": m.values.get("rpm") if m else None, "explained_g": m.analysis.get("explained_g") if m else None,
        "diagnoses": [diagnosis_dict(db, d, vessel, p) for d in active_diagnoses(db, vessel.id)], "closed_diagnoses": [diagnosis_dict(db, d, vessel, p) for d in closed],
        "savings": savings(db, vessel.id, p), "slip_pct": analysis.recent_slip(db, vessel.id),
    }


# ------------------------------------------------------------------------------------------------------------------ trends

TRENDS = {**{k: (q.name, q.unit, q.decimals) for k, q in QUANTITIES.items()}, "cost": ("Waste", "$/day", 0), "slip": ("Speed lost to the hull", "%", 1),
          "speed": ("Speed", "knots", 1), "load": ("Engine load", "%", 0), "daily_fuel": ("Fuel burned", "t/day", 1)}
_NOON_FIELDS = {"slip": "slip_pct", "speed": "speed", "daily_fuel": "consumption_t", "load": "load"}


def trend(db: Session, vessel: models.Vessel, key: str, months: int = 12) -> dict:
    """Engine quantities as the difference from the new engine, so different loads and climates can be compared."""
    since = clock.now_utc() - timedelta(days=months * 30.5)
    name, unit, dec = TRENDS[key]
    out = {"vessel_id": vessel.id, "vessel": vessel.name, "key": key, "name": name, "unit": unit, "decimals": dec, "reference": None, "relative": False}
    if key in _NOON_FIELDS:
        field = _NOON_FIELDS[key]
        N = models.NoonReport
        rows = db.query(N).filter(N.vessel_id == vessel.id, N.day >= clock.local(since).date()).order_by(N.day).all()
        factor, weeks = 100 if key == "load" else 1, {}
        for r in rows:
            if getattr(r, field) is not None:
                weeks.setdefault(r.day - timedelta(days=r.day.weekday()), []).append(getattr(r, field) * factor)
        out["points"] = [{"at": k.isoformat(), "value": round(sum(v) / len(v), max(dec, 1))} for k, v in weeks.items()]
        return out
    M = models.Measurement
    rows = db.query(M).filter(M.vessel_id == vessel.id, M.taken_at >= since).order_by(M.taken_at).all()
    p, points = prices(db), []
    for r in rows:
        if key == "cost":
            v = _waste(vessel, r.analysis.get("excess_g") or 0, vessel.engine.mcr_kw * r.load, p)["usd_day"]
        else:
            v = r.analysis.get("deviations", {}).get(key)
        if v is not None:
            points.append({"at": r.taken_at.date().isoformat(), "value": round(v, dec), "load": r.load, "reliable": r.analysis.get("reliable", True)})
    out |= {"points": points, "reference": 0.0, "relative": key != "cost"}
    return out


def curve(db: Session, vessel: models.Vessel, key: str = "sfoc") -> dict:
    c, q = ShopCurve(vessel.engine.shop_test), QUANTITIES[key]
    dec = 0 if key == "tc_speed" else q.decimals
    line = [{"load": round(x / 100, 2), "value": round(c.at(key, x / 100), dec + 1)} for x in range(int(c.loads[0] * 100), int(c.loads[-1] * 100) + 1, 3)] if c.at(key, 0.75) is not None else []
    rows = db.query(models.Measurement).filter_by(vessel_id=vessel.id).order_by(models.Measurement.taken_at).all()
    return {"vessel_id": vessel.id, "vessel": vessel.name, "key": key, "name": q.name, "unit": "rpm" if key == "tc_speed" else q.unit, "decimals": dec, "line": line,
            "measurements": [{"load": m.load, "value": round(m.analysis["iso"][key], dec + 1), "at": m.taken_at.date().isoformat(), "latest": m is rows[-1]} for m in rows if m.analysis.get("iso", {}).get(key) is not None]}


def intervention_dict(db: Session, i: models.Intervention) -> dict:
    vessel = db.get(models.Vessel, i.vessel_id)
    return {"id": i.id, "vessel_id": i.vessel_id, "vessel": vessel.name, "diagnosis_id": i.diagnosis_id, "title": i.title, "description": i.description, "priority": i.priority, "location": i.location,
            "due_date": i.due_date.isoformat() if i.due_date else None, "overdue": bool(i.due_date and i.due_date < clock.today() and i.status != "done"), "status": i.status,
            "saving_usd_day": i.saving_usd_day, "version": i.version, "created_at": i.created_at.isoformat(), "completed_at": i.completed_at.isoformat() if i.completed_at else None}


def interventions(db: Session, vessel_id: str | None = None, *, open_only: bool = False) -> list[dict]:
    q = db.query(models.Intervention)
    if vessel_id:
        q = q.filter_by(vessel_id=vessel_id)
    if open_only:
        q = q.filter(models.Intervention.status != "done")
    weight = {"high": 0, "medium": 1, "low": 2}
    rows = sorted(q.all(), key=lambda i: (i.status == "done", i.due_date or clock.in_days(3650), weight.get(i.priority, 1)))
    return [intervention_dict(db, i) for i in rows]


def optimization_dict(db: Session, o: models.Optimization) -> dict:
    vessel = db.get(models.Vessel, o.vessel_id)
    cost = _waste(vessel, o.saving_g_kwh, vessel.engine.mcr_kw * o.load, prices(db))
    iso = lambda d: d.isoformat() if d else None
    moves = [{**v, "from": o.baseline.get(v["key"], 0.0), "to": o.recommended.get(v["key"], 0.0)} for v in lever_dicts(vessel.engine)]
    return {"id": o.id, "vessel_id": o.vessel_id, "vessel": vessel.name, "load": o.load, "status": o.status, "baseline": o.baseline, "recommended": o.recommended, "adjustments": moves,
            "changes": any(v["from"] != v["to"] for v in moves), "trials": o.trials, "constraints": o.constraints, "chart": o.chart, "saving_g_kwh": o.saving_g_kwh, "uncertainty_g_kwh": o.uncertainty_g_kwh,
            "saving": _rounded(cost), "verified_saving_g_kwh": o.verified_saving_g_kwh, "simulated": vessel.is_demo, "created_at": iso(o.created_at), "applied_at": iso(o.applied_at), "verified_at": iso(o.verified_at)}


def optimizations(db: Session, vessel_id: str | None = None, limit: int = 30) -> list[dict]:
    q = db.query(models.Optimization)
    return [optimization_dict(db, o) for o in (q.filter_by(vessel_id=vessel_id) if vessel_id else q).order_by(models.Optimization.created_at.desc()).limit(limit).all()]
