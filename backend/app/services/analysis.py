"""The full round of a measurement: ISO → comparison with the shop test → diagnosis → excess → check of promised savings."""

from __future__ import annotations

import uuid
from datetime import datetime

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
    db.flush()
    M = models.Measurement
    previous = db.query(M).filter(M.vessel_id == vessel.id, M.taken_at < m.taken_at, M.id != m.id).order_by(M.taken_at.desc()).first()
    is_latest = db.query(M.id).filter(M.vessel_id == vessel.id, M.taken_at > m.taken_at).first() is None
    if not is_latest:  # an old measurement enriches the history, it does not change today's state
        return []
    D = models.Diagnosis
    active = db.query(D).filter(D.vessel_id == vessel.id, D.status.in_((*ACTIVE, "dismissed")), D.fault != "fouled_hull").all()
    seen = []
    for t in found:
        d = next((x for x in active if x.fault == t.fault and x.cylinder == t.cylinder), None)
        if d is None:
            d = D(id=new_id("dia"), vessel_id=vessel.id, fault=t.fault, cylinder=t.cylinder, status="open", opened_at=when, updated_at=when)
            db.add(d)
        d.measurement_id, d.confidence, d.severity, d.cost_g_kwh = m.id, round(t.confidence, 3), diagnostics.severity(t), round(t.cost_g_kwh, 2)
        d.intensity, d.evidence, d.updated_at = round(t.intensity, 2), t.evidence, when
        seen.append(d)
    for d in active:
        visible = any(c.get("n") == d.cylinder for c in m.cylinders or []) if d.cylinder else diagnostics.observable(d.fault, m.analysis["deviations"])
        if d not in seen and d.status != "dismissed" and visible:  # if it was not measured, the problem stays open
            d.status, d.closed_at, d.updated_at = "resolved", when, when
            if _verify_intervention(db, vessel, m, previous, d):
                vessel.engine.baseline_epoch_at = m.taken_at  # a repaired engine: what came before no longer describes it
    _verify_adjustment(db, vessel, m, when)
    db.flush()
    return seen


def _measured_g(before: models.Measurement | None, after: models.Measurement) -> float | None:
    if before is None or not (before.analysis.get("reliable") and after.analysis.get("reliable")):
        return None
    a, b = before.analysis.get("sfoc_rise"), after.analysis.get("sfoc_rise")
    return None if a is None or b is None else a - b


def _book(db: Session, vessel: models.Vessel, m: models.Measurement, source: str, source_id: str | None, description: str, g: float) -> None:
    t = costs.tonnes_per_day(costs.actual_g_kwh(g, vessel.fuel), vessel.engine.mcr_kw * m.load)
    db.add(models.Saving(id=new_id("ris"), vessel_id=vessel.id, source=source, source_id=source_id, description=description[:200], g_kwh=round(g, 2), t_day=round(t, 3), since=clock.local(m.taken_at).date()))


def _verify_intervention(db: Session, vessel: models.Vessel, m: models.Measurement, before: models.Measurement | None, d: models.Diagnosis) -> bool:
    """A saving is booked only if a job was done and the next measurement confirms it."""
    i = db.query(models.Intervention).filter_by(diagnosis_id=d.id, status="done").first()
    g = _measured_g(before, m)
    if i is not None and g is not None and g >= MIN_SAVING:
        _book(db, vessel, m, "intervention", i.id, i.title, g)
    return i is not None


def _verify_adjustment(db: Session, vessel: models.Vessel, m: models.Measurement, when: datetime) -> None:
    O = models.Optimization
    o = db.query(O).filter_by(vessel_id=vessel.id, status="applied").order_by(O.applied_at.desc()).first()
    if o is None or m.taken_at < (o.applied_at or m.taken_at) or (m.adjustments or {}) != {k: v for k, v in o.recommended.items() if v}:
        return
    before = db.get(models.Measurement, o.measurement_id) if o.measurement_id else None
    g = _measured_g(before, m)
    if g is None:
        return
    o.status, o.verification_measurement_id, o.verified_saving_g_kwh, o.verified_at = "verified", m.id, round(g, 2), when
    if g >= MIN_SAVING:
        _book(db, vessel, m, "adjustment", o.id, "New engine setting", g)


def recent_slip(db: Session, vessel_id: str, days: int = 21) -> float | None:
    """Speed lost to the hull: median of the calm-sea days."""
    N = models.NoonReport
    rows = db.query(N.slip_pct).filter(N.vessel_id == vessel_id, N.slip_pct.is_not(None), N.wind_beaufort <= 5).order_by(N.day.desc()).limit(days).all()
    return float(np.median([r[0] for r in rows])) if len(rows) >= 5 else None


def slip_range(db: Session, vessel_id: str, slip: float, days: int = 21) -> tuple[float, float]:
    """Interquartile range of the calm-sea slip readings around the diagnosed value."""
    N = models.NoonReport
    rows = db.query(N.slip_pct).filter(N.vessel_id == vessel_id, N.slip_pct.is_not(None), N.wind_beaufort <= 5).order_by(N.day.desc()).limit(days).all()
    if len(rows) < 5:
        return slip, slip
    low, high = np.percentile([r[0] for r in rows], [25, 75])
    return float(min(low, slip)), float(max(high, slip))


def hull_cost(vessel: models.Vessel, slip: float, load: float) -> float:
    """Extra t/day: at constant speed power grows roughly with the cube of the speed lost, beyond the normal 2%."""
    engine = vessel.engine
    sfoc = ShopCurve(engine.shop_test).at("sfoc", load) or 170
    return costs.tonnes_per_day(costs.actual_g_kwh(sfoc, vessel.fuel), engine.mcr_kw * load) * (1 - (1 - max(slip - 2, 0) / 100) ** 3)


def check_hull(db: Session, vessel: models.Vessel, when: datetime) -> None:
    db.flush()
    s = recent_slip(db, vessel.id)
    D = models.Diagnosis
    d = db.query(D).filter(D.vessel_id == vessel.id, D.fault == "fouled_hull", D.status.in_(ACTIVE)).first()
    if s is None or s < FOULED_SLIP:
        if d is not None:
            d.status, d.closed_at = "resolved", when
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
