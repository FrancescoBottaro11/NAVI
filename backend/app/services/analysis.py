"""The full round of a measurement: ISO → comparison with the shop test → diagnosis → excess → check of promised savings."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import numpy as np
from sqlalchemy.orm import Session

from app import clock, models
from app.data.faults import CARDS
from app.physics import costs, diagnostics, iso, simulator
from app.physics.channels import CHANNELS, QUANTITIES
from app.physics.curves import ShopCurve
from app.physics.twin import effects, levers

ESSENTIAL = ("sfoc", "pmax", "pcomp", "pscav", "t_exh")
ACTIVE = ("open", "in_progress")
MIN_SAVING = 0.4  # g/kWh: below this it cannot be called a saving
PROVEN_LOWER, PROVEN_MEAN = 0.2, 0.4  # g/kWh: lower 90% bound, or mean of two or more readings, to call a saving confirmed
HULL_DAYS, HULL_GAIN = 7, 2.0  # calm days needed to judge the hull; points of slip a cleaning must win back
FOULED_SLIP = 5.0  # % of speed lost


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _checks(v: dict, load: float, cylinders: list) -> tuple[list[str], bool]:
    """Impossible or missing data, said before trusting the diagnosis: (warnings, something is implausible)."""
    warnings, implausible = [], False
    if v.get("pmax") and v.get("pcomp") and v["pcomp"] >= v["pmax"]:
        warnings.append("Compression pressure is higher than peak pressure: the two values look swapped.")
        implausible = True
    if v.get("sfoc") and not 140 <= v["sfoc"] <= 260:
        warnings.append("Specific fuel consumption is outside any possible value: check power and fuel flow.")
        implausible = True
    if v.get("pscav") and load > 0.5 and v["pscav"] < 1.6:
        warnings.append("Scavenge air pressure is too low for this load: it may be gauge rather than absolute.")
    missing = [QUANTITIES[k].name for k in ESSENTIAL if v.get(k) is None]
    if missing:
        warnings.append("Missing: " + ", ".join(missing) + ". The diagnosis is less certain.")
    if not cylinders:
        warnings.append("The single-cylinder readings are missing.")
    return warnings, implausible


def analyse(engine: models.Engine, values: dict, cylinders: list[dict], load: float, adjustments: dict) -> tuple[dict, list[diagnostics.Finding]]:
    curve = ShopCurve(engine.shop_test)
    values, derived = iso.derive_dt_cooler(values)
    corrected = iso.to_iso(values, adjusted=iso.uses_adjusted_pmax(engine), backpressure_offset=iso.structural_backpressure(engine))
    dev = curve.deviations(corrected, load)
    expected = {k: v for k, v in curve.all(load).items() if k in CHANNELS}
    # The effect of settings changed on purpose is not a fault
    group = levers(engine.maker, engine.control)
    x = np.array([[float((adjustments or {}).get(v.key, 0.0)) for v in group]])
    drift = min(dev.get("pmax", 0.0) - (float(x[0, 0]) if group[0].key in ("pmax", "vit") else 0.0), 0.0)
    e = effects(x, group, load, expected.get("pscav") or 3.0, drift=drift)
    clean = {k: s - float(e[k][0]) if k in e else s for k, s in dev.items()}
    cap = diagnostics.MAX_CALIBRATED if (engine.limits or {}).get("calibrated_signatures") else diagnostics.MAX_CONFIDENCE
    found = diagnostics.diagnose_engine(clean, simulator.load_scale(curve, load), cap)
    # A late injection already compensated by the setting is no longer a problem to solve
    found = [t for t in found if not (t.fault == "retarded_injection" and dev.get("pmax", 0) > -3)]
    found += diagnostics.diagnose_cylinders(cylinders, cap)
    doubtful = next((t for t in found if CARDS[t.fault].family == "measurement" and t.cylinder is None), None)
    rise = dev.get("sfoc")
    if doubtful is not None:
        doubtful.cost_g_kwh = 0.0
    excess = 0.0 if rise is None or doubtful is not None or rise < (0.5 if found else QUANTITIES["sfoc"].sigma) else rise
    explained = sum(t.cost_g_kwh for t in found)
    if explained > excess > 0:  # the sum cannot exceed what was measured
        for t in found:
            t.cost_g_kwh *= excess / explained
        explained = excess
    warnings, implausible = _checks(values, load, cylinders)
    if derived:
        warnings.append(derived)
    if engine.maker.lower().startswith(("wingd", "wärtsilä", "wartsila")):
        warnings.append("Approximate ISO correction: the maker does not publish its coefficients.")
    result = {
        "iso": {k: round(corrected[k], 3) for k in CHANNELS if corrected.get(k) is not None}, "expected": {k: round(v, 3) for k, v in expected.items()},
        "deviations": {k: round(v, 3) for k, v in dev.items()}, "excess_g": round(excess, 2), "sfoc_rise": round(rise, 2) if rise is not None else None,
        "explained_g": round(min(explained, excess), 2), "reliable": doubtful is None and not implausible, "warnings": warnings,
    }
    return result, found


def record(db: Session, vessel: models.Vessel, m: models.Measurement, *, when: datetime | None = None) -> list[models.Diagnosis]:
    """Analyse the measurement, save it and update diagnoses and savings. `when` is used by the demo history."""
    when = when or clock.now_utc()
    m.analysis, found = analyse(vessel.engine, m.values, m.cylinders, m.load, m.adjustments)
    if m.flagged_unreliable:
        m.analysis = {**m.analysis, "reliable": False, "warnings": [*m.analysis["warnings"], f"Flagged as unreliable: {m.flag_reason or 'no reason given'}."]}
        db.flush()
        return []
    db.flush()
    M = models.Measurement
    usable = M.flagged_unreliable.is_not(True)
    previous = db.query(M).filter(M.vessel_id == vessel.id, M.taken_at < m.taken_at, M.id != m.id, usable).order_by(M.taken_at.desc()).first()
    is_latest = db.query(M.id).filter(M.vessel_id == vessel.id, M.taken_at > m.taken_at, usable).first() is None
    if not is_latest:  # an old measurement enriches the history, it does not change today's state
        return []
    D = models.Diagnosis
    active = db.query(D).filter(D.vessel_id == vessel.id, D.status.in_((*ACTIVE, "dismissed")), D.fault != "fouled_hull").all()
    seen, opened, closed = [], [], []
    booked_before = {r[0] for r in db.query(models.Saving.id).filter_by(vessel_id=vessel.id)}
    for t in found:
        d = next((x for x in active if x.fault == t.fault and x.cylinder == t.cylinder), None)
        if d is None:
            d = D(id=new_id("dia"), vessel_id=vessel.id, fault=t.fault, cylinder=t.cylinder, status="open", opened_at=when, updated_at=when)
            db.add(d)
            opened.append(d.id)
        d.measurement_id, d.confidence, d.severity, d.cost_g_kwh = m.id, round(t.confidence, 3), diagnostics.severity(t), round(t.cost_g_kwh, 2)
        d.intensity, d.evidence, d.updated_at = round(t.intensity, 2), t.evidence, when
        seen.append(d)
    for d in active:
        visible = any(c.get("n") == d.cylinder for c in m.cylinders or []) if d.cylinder else diagnostics.observable(d.fault, m.analysis["deviations"])
        if d not in seen and d.status != "dismissed" and visible:  # if it was not measured, the problem stays open
            d.status, d.closed_at, d.updated_at = "resolved", when, when
            closed.append(d.id)
            if _verify_intervention(db, vessel, m, previous, d):
                vessel.engine.baseline_epoch_at = m.taken_at  # a repaired engine: what came before no longer describes it
    _reverify(db, vessel, m)
    _verify_adjustment(db, vessel, m, when)
    db.flush()
    booked = [r[0] for r in db.query(models.Saving.id).filter_by(vessel_id=vessel.id) if r[0] not in booked_before]
    # What this measurement changed, so that it can be taken back
    m.analysis = {**m.analysis, "opened": opened, "closed": closed, "booked": booked}
    db.flush()
    return seen


def recompute(db: Session, vessel: models.Vessel, removed: models.Measurement) -> None:
    """Take back what a measurement did and judge the vessel on the latest one that is left."""
    changed = removed.analysis or {}
    for i in changed.get("booked", []):
        if (s := db.get(models.Saving, i)) is not None:
            db.delete(s)
    for i in changed.get("closed", []):
        if (d := db.get(models.Diagnosis, i)) is not None:
            d.status, d.closed_at = "open", None
    for i in changed.get("opened", []):
        d = db.get(models.Diagnosis, i)
        if d is not None and db.query(models.Intervention.id).filter_by(diagnosis_id=i).first() is None:
            db.delete(d)
    for o in db.query(models.Optimization).filter_by(vessel_id=vessel.id, verification_measurement_id=removed.id):
        o.status, o.verification_measurement_id, o.verified_saving_g_kwh, o.verified_at = "applied", None, None, None
    if vessel.engine.baseline_epoch_at == removed.taken_at:
        vessel.engine.baseline_epoch_at = None
    db.flush()
    M = models.Measurement
    latest = db.query(M).filter(M.vessel_id == vessel.id, M.id != removed.id, M.flagged_unreliable.is_not(True)).order_by(M.taken_at.desc()).first()
    if latest is not None:
        record(db, vessel, latest)


def _comparable(db: Session, vessel_id: str, load: float, *, since: datetime | None = None, before: datetime | None = None, adjustments: dict | None = None) -> list[models.Measurement]:
    """Up to three reliable measurements around this load, the closest in time to the change."""
    M = models.Measurement
    q = db.query(M).filter(M.vessel_id == vessel_id, M.flagged_unreliable.is_not(True))
    q = q.filter(M.taken_at >= since).order_by(M.taken_at) if since is not None else q.filter(M.taken_at < before).order_by(M.taken_at.desc())
    rows = [x for x in q if abs(x.load - load) <= 0.10 and x.analysis.get("reliable") and x.analysis.get("sfoc_rise") is not None and (adjustments is None or (x.adjustments or {}) == adjustments)]
    return rows[:3]


def compare(before: list[models.Measurement], after: list[models.Measurement]) -> dict | None:
    """The saving seen between two groups of measurements, with its 95% range and how sure it is."""
    if not before or not after:
        return None
    mean = lambda rows: sum(x.analysis["sfoc_rise"] for x in rows) / len(rows)
    g = mean(before) - mean(after)
    error = QUANTITIES["sfoc"].sigma * float(np.sqrt(1 / len(before) + 1 / len(after)))
    if g - 1.645 * error > PROVEN_LOWER or (len(after) >= 2 and g >= PROVEN_MEAN):
        status = "confirmed"
    elif len(after) == 1 and g >= MIN_SAVING:
        status = "provisional"
    else:
        status = "unconfirmed"
    return {"g": g, "ci": 1.96 * error, "status": status, "n_before": len(before), "n_after": len(after)}


def _measured_g(before: models.Measurement | None, after: models.Measurement) -> float | None:
    if before is None or not (before.analysis.get("reliable") and after.analysis.get("reliable")):
        return None
    a, b = before.analysis.get("sfoc_rise"), after.analysis.get("sfoc_rise")
    return None if a is None or b is None else a - b


def _book(db: Session, vessel: models.Vessel, m: models.Measurement, source: str, source_id: str | None, description: str, found: dict, *, t_day: float | None = None) -> None:
    """Write or update the saving of a job or a setting. One entry per source."""
    s = db.query(models.Saving).filter_by(source=source, source_id=source_id).first() if source_id else None
    if found["status"] == "unconfirmed":
        if s is not None:
            db.delete(s)
        return
    g = found["g"]
    t = t_day if t_day is not None else costs.tonnes_per_day(costs.actual_g_kwh(g, vessel.fuel), vessel.engine.mcr_kw * m.load)
    if s is None:
        s = models.Saving(id=new_id("ris"), vessel_id=vessel.id, source=source, source_id=source_id, description=description[:200], since=clock.local(m.taken_at).date())
        db.add(s)
    s.g_kwh, s.t_day, s.confidence_status, s.ci_95_g_kwh = round(g, 2), round(t, 3), found["status"], round(found["ci"], 2)
    s.n_before, s.n_after = found["n_before"], found["n_after"]


def _intervention_result(db: Session, vessel: models.Vessel, m: models.Measurement, i: models.Intervention) -> dict | None:
    done = i.completed_at or m.taken_at
    start = min(done, m.taken_at)
    before = _comparable(db, vessel.id, m.load, before=start)
    after = _comparable(db, vessel.id, m.load, since=start)
    return compare(before, after)


def _verify_intervention(db: Session, vessel: models.Vessel, m: models.Measurement, before: models.Measurement | None, d: models.Diagnosis) -> bool:
    """A saving is booked only if a job was done and the next measurements confirm it."""
    i = db.query(models.Intervention).filter_by(diagnosis_id=d.id, status="done").first()
    if i is None:
        return False
    if (found := _intervention_result(db, vessel, m, i)) is not None:
        _book(db, vessel, m, "intervention", i.id, i.title, found)
    return True


def _reverify(db: Session, vessel: models.Vessel, m: models.Measurement) -> None:
    """A second and third measurement turn a provisional saving into a confirmed one, or take it away."""
    for s in db.query(models.Saving).filter_by(vessel_id=vessel.id, source="intervention", confidence_status="provisional").all():
        i = db.get(models.Intervention, s.source_id or "")
        if i is not None and clock.local(m.taken_at).date() > s.since and (found := _intervention_result(db, vessel, m, i)) is not None:
            _book(db, vessel, m, "intervention", i.id, i.title, found)


def _applied(vessel: models.Vessel, o: models.Optimization, m: models.Measurement) -> str | None:
    """'full' or 'partial' when the measurement was taken with the recommended setting, or part of it; otherwise None."""
    steps = {v.key: v.step for v in levers(vessel.engine.maker, vessel.engine.control)}
    used, full, moved = m.adjustments or {}, True, False
    for key, step in steps.items():
        base, target, value = (float(x.get(key, 0.0)) for x in (o.baseline or {}, o.recommended or {}, used))
        if not min(base, target) - step / 2 <= value <= max(base, target) + step / 2:
            return None
        full = full and abs(value - target) <= step / 2
        moved = moved or abs(value - base) > step / 2
    return ("full" if full else "partial") if moved else None


def _verify_adjustment(db: Session, vessel: models.Vessel, m: models.Measurement, when: datetime) -> None:
    O = models.Optimization
    o = db.query(O).filter(O.vessel_id == vessel.id, O.status.in_(("applied", "verified"))).order_by(O.applied_at.desc()).first()
    if o is None or o.applied_at is None or m.taken_at < o.applied_at or (how := _applied(vessel, o, m)) is None:
        return
    after = [x for x in _comparable(db, vessel.id, o.load, since=o.applied_at) if _applied(vessel, o, x)]
    before = _comparable(db, vessel.id, o.load, before=o.applied_at)
    if (found := compare(before, after)) is None:
        return
    o.status, o.verification_measurement_id, o.verified_saving_g_kwh, o.verified_at = "verified", m.id, round(found["g"], 2), when
    o.chart = {**(o.chart or {}), "verification": {**{k: round(v, 2) if isinstance(v, float) else v for k, v in found.items()}, "partial": how == "partial"}}
    _book(db, vessel, m, "adjustment", o.id, "New engine setting" + (" (partial adjustment applied)" if how == "partial" else ""), found)


def calm_days(db: Session, vessel_id: str, *, after: date | None = None) -> list:
    """Days fit to judge the hull: the last 30, under way at least 12 hours, calm sea, similar draught."""
    N = models.NoonReport
    last = db.query(N.day).filter_by(vessel_id=vessel_id).order_by(N.day.desc()).first()
    if last is None:
        return []
    q = db.query(N).filter(N.vessel_id == vessel_id, N.day > last[0] - timedelta(days=30), N.slip_pct.is_not(None), N.sea_hours >= 12)
    if after is not None:
        q = q.filter(N.day > after)
    rows = q.order_by(N.day).all()
    calm = [r for r in rows if (r.wind_beaufort or 0) <= 4]
    if len(calm) < HULL_DAYS:
        calm = [r for r in rows if (r.wind_beaufort or 0) <= 5]
    drafts = [r.draft_m for r in calm if r.draft_m]
    if drafts:
        usual = float(np.median(drafts))
        calm = [r for r in calm if not r.draft_m or abs(r.draft_m - usual) <= 0.15 * usual]
    return calm


def recent_slip(db: Session, vessel_id: str, *, after: date | None = None) -> float | None:
    """Speed lost to the hull: median of the calm-sea days."""
    rows = calm_days(db, vessel_id, after=after)
    return float(np.median([r.slip_pct for r in rows])) if len(rows) >= HULL_DAYS else None


def slip_range(db: Session, vessel_id: str, slip: float) -> tuple[float, float]:
    """Interquartile range of the calm-sea slip readings around the diagnosed value."""
    rows = calm_days(db, vessel_id)
    if len(rows) < HULL_DAYS:
        return slip, slip
    low, high = np.percentile([r.slip_pct for r in rows], [25, 75])
    return float(min(low, slip)), float(max(high, slip))


def hull_cost(vessel: models.Vessel, slip: float, load: float) -> float:
    """Extra t/day: at constant speed power grows roughly with the cube of the speed lost, beyond the normal 2%."""
    engine = vessel.engine
    sfoc = ShopCurve(engine.shop_test).at("sfoc", load) or 170
    return costs.tonnes_per_day(costs.actual_g_kwh(sfoc, vessel.fuel), engine.mcr_kw * load) * (1 - (1 - max(slip - 2, 0) / 100) ** 3)


def check_hull(db: Session, vessel: models.Vessel, when: datetime) -> None:
    db.flush()
    D, inter = models.Diagnosis, models.Intervention
    d = db.query(D).filter(D.vessel_id == vessel.id, D.fault == "fouled_hull", D.status.in_(ACTIVE)).first()
    job = db.query(inter).filter_by(diagnosis_id=d.id, status="done").first() if d is not None else None
    # On a real vessel only days after the cleaning count; the demo rewrites its own
    s = recent_slip(db, vessel.id, after=clock.local(job.completed_at).date() if job is not None and job.completed_at and not vessel.is_demo else None)
    if s is None:
        return
    cleaned = job is not None and d.intensity - s >= HULL_GAIN
    if cleaned or (job is None and s < FOULED_SLIP):
        if d is None:
            return
        d.status, d.closed_at = "resolved", when
        if cleaned:
            M = models.Measurement
            last = db.query(M).filter_by(vessel_id=vessel.id).order_by(M.taken_at.desc()).first()
            load = last.load if last else 0.7
            t_day = hull_cost(vessel, d.intensity, load) - hull_cost(vessel, s, load)
            g = t_day / (vessel.engine.mcr_kw * load * 24 / 1e6)
            row = models.Saving(id=new_id("ris"), vessel_id=vessel.id, source="intervention", source_id=job.id, description=job.title[:200], g_kwh=round(g, 2), t_day=round(t_day, 3),
                                since=clock.today(), confidence_status="confirmed")
            db.add(row)
        return
    if s < FOULED_SLIP:
        return
    if d is None:
        d = D(id=new_id("dia"), vessel_id=vessel.id, fault="fouled_hull", status="open", opened_at=when, updated_at=when)
        db.add(d)
    d.confidence, d.severity, d.cost_g_kwh, d.intensity, d.updated_at = 0.85, "high", 0.0, round(s, 2), when
    d.evidence = [{"key": "slip", "name": "Speed lost at the same power", "delta": round(s, 1), "unit": "%", "weight": round(s, 1)}]


def simulate_measurement(db: Session, vessel: models.Vessel, *, reason: str) -> models.Measurement:
    """Demo vessels only: the check measurement that would be taken on board after a job or a setting change."""
    M = models.Measurement
    last = db.query(M).filter_by(vessel_id=vessel.id).order_by(M.taken_at.desc()).first()
    when = max(clock.now_utc(), last.taken_at)
    amb = {k: last.values[k] for k in ("t_air", "t_water", "p_ambient", "lcv") if last.values.get(k) is not None}
    n = db.query(M).filter_by(vessel_id=vessel.id).count()
    v, c = simulator.measure(vessel.engine, last.load, vessel.engine.adjustments, amb, int(vessel.engine.simulation.get("seed", 0)) * 1000 + n + 500)
    m = M(id=new_id("mis"), vessel_id=vessel.id, taken_at=when, source="test", file_name=reason[:200], load=last.load, values=v, cylinders=c, adjustments=dict(vessel.engine.adjustments or {}), created_at=when)
    db.add(m)
    db.flush()
    record(db, vessel, m)
    return m
