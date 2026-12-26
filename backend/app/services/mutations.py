"""The operations that change something. Used by both the chat (with Undo or Confirm) and the pages."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import clock, models
from app.constants import DIAGNOSIS_STATES, FUELS, INTERVENTION_STATES, LOCATIONS, PRIORITIES, VESSEL_TYPES
from app.data.faults import CARDS
from app.errors import http_error
from app.physics import costs
from app.physics.twin import levers
from app.services import analysis, optimization, views

# ------------------------------------------------------------------------------------------------------ snapshot and restore

_DIAGNOSIS_FIELDS = ("status", "measurement_id", "confidence", "severity", "cost_g_kwh", "intensity", "evidence", "note")


def snapshot(db: Session, vessel: models.Vessel) -> dict:
    """The vessel's state before an operation that changes others in a chain, so it can be taken back exactly."""
    db.flush()
    ids = lambda t: [r[0] for r in db.query(t.id).filter(t.vessel_id == vessel.id).all()]
    return {
        "adjustments": dict(vessel.engine.adjustments or {}), "simulation": dict(vessel.engine.simulation or {}),
        "epoch": vessel.engine.baseline_epoch_at.isoformat() if vessel.engine.baseline_epoch_at else None,
        "measurements": ids(models.Measurement), "savings": ids(models.Saving),
        "diagnoses": {d.id: {**{k: getattr(d, k) for k in _DIAGNOSIS_FIELDS}, "closed": bool(d.closed_at)} for d in db.query(models.Diagnosis).filter_by(vessel_id=vessel.id)},
        "optimizations": {o.id: o.status for o in db.query(models.Optimization).filter_by(vessel_id=vessel.id)},
        "noon": {str(r.id): [r.slip_pct, r.excess_t] for r in db.query(models.NoonReport).filter_by(vessel_id=vessel.id).order_by(models.NoonReport.day.desc()).limit(30)},
    }


def restore(db: Session, vessel: models.Vessel, s: dict) -> None:
    vessel.engine.adjustments, vessel.engine.simulation = s["adjustments"], s["simulation"]
    vessel.engine.baseline_epoch_at = datetime.fromisoformat(s["epoch"]) if s.get("epoch") else None
    M, S = models.Measurement, models.Saving
    db.query(M).filter(M.vessel_id == vessel.id, M.id.not_in(s["measurements"]), M.source == "test").delete(synchronize_session=False)
    db.query(S).filter(S.vessel_id == vessel.id, S.id.not_in(s["savings"])).delete(synchronize_session=False)
    for key, (slip, excess) in s.get("noon", {}).items():
        if (r := db.get(models.NoonReport, int(key))) is not None:
            r.slip_pct, r.excess_t = slip, excess
    for d in db.query(models.Diagnosis).filter_by(vessel_id=vessel.id).all():
        before = s["diagnoses"].get(d.id)
        if before is None:
            db.delete(d)
            continue
        for k in _DIAGNOSIS_FIELDS:
            setattr(d, k, before[k])
        if not before["closed"]:
            d.closed_at = None
    for o in db.query(models.Optimization).filter_by(vessel_id=vessel.id).all():
        if s["optimizations"].get(o.id):
            o.status = s["optimizations"][o.id]
    db.flush()


# ------------------------------------------------------------------------------------------------------------ interventions


def vessel_or_404(db: Session, vessel_id: str) -> models.Vessel:
    v = db.get(models.Vessel, vessel_id or "")
    if v is None:
        raise http_error(404, "vessel_not_found", "This vessel does not exist.")
    return v


def intervention_or_404(db: Session, intervention_id: str) -> models.Intervention:
    r = db.get(models.Intervention, intervention_id or "")
    if r is None:
        raise http_error(404, "intervention_not_found", "This intervention no longer exists.")
    return r


def _choice(value, allowed, name):
    if value not in allowed:
        raise http_error(422, "invalid", f"{name}: choose between {', '.join(a.replace('_', ' ') for a in allowed)}.")
    return value


def create_intervention(db: Session, vessel: models.Vessel, *, diagnosis: models.Diagnosis | None = None, title: str = "", description: str = "",
                        priority: str | None = None, location: str | None = None, due_date: date | None = None) -> models.Intervention:
    s = CARDS[diagnosis.fault] if diagnosis else None
    title = " ".join((title or "").split())[:200] or (s.remedy.split(".")[0] + (f" (cylinder {diagnosis.cylinder})" if diagnosis.cylinder else "") if s else "")
    if not title:
        raise http_error(422, "title", "What needs doing? Give me a title for the intervention.")
    if due_date and due_date < clock.today():
        raise http_error(422, "due_date", "That due date has already passed: give me a date from today onwards.")
    usd = views.diagnosis_dict(db, diagnosis, vessel)["cost"]["usd_day"] if diagnosis else None
    i = models.Intervention(
        id=analysis.new_id("int"), vessel_id=vessel.id, diagnosis_id=diagnosis.id if diagnosis else None, title=title[0].upper() + title[1:],
        description=description or (f"{s.remedy} First: {s.check}" if s else ""),
        priority=_choice(priority or (diagnosis.severity if diagnosis else "medium"), PRIORITIES, "Priority"),
        location=_choice(location or (s.location if s else "in_port"), LOCATIONS, "Location"), due_date=due_date, saving_usd_day=usd, created_at=clock.now_utc(),
    )
    db.add(i)
    if diagnosis and diagnosis.status == "open":
        diagnosis.status = "in_progress"
    db.flush()
    return i


INTERVENTION_FIELDS = ("title", "description", "priority", "location", "due_date", "status")


def update_intervention(db: Session, i: models.Intervention, changes: dict) -> str:
    """Apply the changes and say what happened. Marking it done on a demo vessel simulates the check measurement."""
    for k, v in changes.items():
        if k not in INTERVENTION_FIELDS:
            continue
        if k == "status":
            _choice(v, INTERVENTION_STATES, "Status")
        elif k == "priority":
            _choice(v, PRIORITIES, "Priority")
        elif k == "location":
            _choice(v, LOCATIONS, "Location")
        elif k == "title" and not (v or "").strip():
            raise http_error(422, "title", "The title cannot be empty.")
        elif k == "due_date" and isinstance(v, str):
            v = date.fromisoformat(v) if v else None
        setattr(i, k, v)
    i.version += 1
    db.flush()
    if changes.get("status") != "done":
        if "status" in changes:
            i.completed_at = None
        return ""
    i.completed_at = clock.now_utc()
    vessel, d = db.get(models.Vessel, i.vessel_id), db.get(models.Diagnosis, i.diagnosis_id or "")
    if d is None or d.status == "resolved":
        return ""
    if d.fault == "fouled_hull" and vessel.is_demo:
        _clean_hull(db, vessel)
        analysis.check_hull(db, vessel, clock.now_utc())
        db.flush()
        return "The simulated noon reports after cleaning show the speed back." if d.status == "resolved" else "The simulated noon reports still show a loss of speed."
    if d.fault == "fouled_hull":
        return "The result will show in the speed in the next noon reports: until then the problem stays open."
    if not vessel.is_demo:
        return "The problem closes when the next measurement confirms it is gone."
    sim = dict(vessel.engine.simulation or {})
    sim["faults"] = [g for g in sim.get("faults", []) if not (g["code"] == d.fault and g.get("cylinder") == d.cylinder)]
    vessel.engine.simulation = sim
    before = {r[0] for r in db.query(models.Saving.id).filter_by(vessel_id=vessel.id)}
    analysis.simulate_measurement(db, vessel, reason="Check measurement after the intervention (simulated)")
    new = next((r for r in db.query(models.Saving).filter_by(vessel_id=vessel.id) if r.id not in before), None)
    if d.status != "resolved":
        return "The simulated check measurement still sees the problem."
    if new is None:
        return "The simulated check measurement no longer sees the problem."
    return f"The simulated check measurement confirms the saving: {new.g_kwh:.1f} g/kWh less."


def _clean_hull(db: Session, vessel: models.Vessel) -> None:
    """Demo vessels only: the recent noon reports as they would look with a clean hull."""
    N = models.NoonReport
    for n, r in enumerate(db.query(N).filter_by(vessel_id=vessel.id).order_by(N.day.desc()).limit(30)):
        if r.slip_pct is not None:
            r.slip_pct, r.excess_t = round(1.5 + (n % 3 - 1) * 0.3, 2), 0.0


def mark_diagnosis(db: Session, d: models.Diagnosis, status: str, note: str = "") -> None:
    _choice(status, DIAGNOSIS_STATES, "Status")
    d.status, d.updated_at = status, clock.now_utc()
    d.note = note or d.note
    d.closed_at = clock.now_utc() if status in ("resolved", "dismissed") else None
    db.flush()


# ----------------------------------------------------------------------------------------------------- prices and settings

PRICE_SETTINGS = {
    "price_vlsfo": ("VLSFO price", "$/t", 50, 5000), "price_hsfo": ("HSFO price", "$/t", 50, 5000), "price_mgo": ("MGO price", "$/t", 50, 5000), "price_lng": ("LNG price", "$/t", 50, 8000),
    "fueleu_surplus_eur_tco2e": ("FuelEU surplus price (estimate)", "€/t CO₂e", 0, 1000),
    "eu_co2_eur": ("European CO₂", "€/t", 0, 1000), "eur_usd_rate": ("Euro-dollar rate", "$ per €", 0.5, 2.5),
}


def set_price(db: Session, key: str, value: float) -> float:
    """Returns the previous value."""
    if key not in PRICE_SETTINGS:
        raise http_error(422, "setting", "This setting does not exist.")
    name, unit, lo, hi = PRICE_SETTINGS[key]
    if not lo <= float(value) <= hi:
        raise http_error(422, "value", f"{name}: the value must be between {lo} and {hi} {unit}.")
    previous = float(views.prices(db)[key])
    for k, v in ((key, float(value)), *([("price_date", clock.today().isoformat())] if key.startswith("price_") else [])):
        r = db.get(models.Setting, k)
        if r is None:
            db.add(models.Setting(key=k, value={"v": v}, updated_at=clock.now_utc()))
        else:
            r.value, r.updated_at = {"v": v}, clock.now_utc()
    db.flush()
    return previous


# ----------------------------------------------------------------------------------------------------------------- vessels


def create_vessel(db: Session, data: dict) -> models.Vessel:
    from app.data import demo

    name = " ".join((data.get("name") or "").split())[:80]
    if not name:
        raise http_error(422, "name", "What is the vessel called?")
    if any(v.name.casefold() == name.casefold() for v in db.query(models.Vessel).all()):
        raise http_error(409, "duplicate", f"There is already a vessel called {name}.")
    try:
        mcr, rpm, cyl = float(data["power_kw"]), float(data.get("rpm") or 100), int(data.get("cylinders") or 6)
    except (KeyError, TypeError, ValueError):
        raise http_error(422, "engine", "I need at least the engine's maximum power, in kW.") from None
    if not (300 <= mcr <= 100_000 and 40 <= rpm <= 1200 and 3 <= cyl <= 20):
        raise http_error(422, "engine", "Check the engine data: power 300-100,000 kW, 40-1,200 rpm, 3-20 cylinders.")
    fuel = (data.get("fuel") or "VLSFO").upper()
    if fuel not in FUELS:
        raise http_error(422, "fuel", "Fuel: choose between VLSFO, HSFO, MGO and LNG.")
    vessel = models.Vessel(
        id=analysis.new_id("nave"), name=name, type=_choice(data.get("type") or "other", VESSEL_TYPES, "Type"), year=data.get("year"), dwt=data.get("dwt"), fuel=fuel,
        sea_days_per_year=int(data.get("sea_days_per_year") or 250), eu_share=min(max(float(data.get("eu_share") or 0), 0), 1), chief_engineer=data.get("chief_engineer"),
        route=[], is_demo=False, notes=data.get("notes") or "", created_at=clock.now_utc(),
    )
    camshaft = (data.get("control") or "electronic") == "camshaft"
    pmax = float(data.get("pmax") or (150 if camshaft else 178))
    turbo = float(data.get("tc_speed") or 17_000)
    curve = data.get("shop_test")
    if not curve:
        curve = demo.shop_test(mcr, rpm, float(data.get("sfoc") or (171 if camshaft else 166)), pmax, pmax - (29 if camshaft else 25), 4.0, turbo, camshaft)
        vessel.notes = (vessel.notes + " " + NO_SHOP_TEST).strip()
    db.add(vessel)
    db.add(models.Engine(
        id=analysis.new_id("mot"), vessel=vessel, maker=data.get("maker") or "MAN B&W", model=data.get("model") or "not given", cylinders=cyl, bore_mm=int(data.get("bore_mm") or 600),
        stroke_mm=int(data.get("stroke_mm") or 2400), mcr_kw=mcr, mcr_rpm=rpm, control="camshaft" if camshaft else "electronic", tc_model=data.get("tc_model") or "", tc_count=1,
        firing_order=[], shop_test=curve, limits={**demo.limits(pmax, turbo, pressure_rise=35 if camshaft else 40, nox=17.0 if (data.get("year") or 2015) < 2011 else 14.4), "limits_source": "generic_estimate", "technical_file_verified": False}, adjustments={}, simulation={},
    ))
    db.flush()
    return vessel


NO_SHOP_TEST = "Shop test not entered: I am using a typical curve. For reliable diagnosis upload the real one."
# Also the note written before the English migration
NO_SHOP_TEST_RE = r"\s*(Shop test not entered:.*?the real one\.|Prova al banco non inserita:.*?quella vera\.)"

VESSEL_FIELDS = {"name": str, "type": str, "fuel": str, "sea_days_per_year": int, "eu_share": float, "chief_engineer": str, "notes": str, "speed_knots": float, "dwt": int, "year": int}
# Kept with the engine data
ENGINE_FIELDS = {"aux_fuel_pct": float, "lng_cycle": str}


def update_vessel(db: Session, vessel: models.Vessel, changes: dict) -> None:
    for k, v in changes.items():
        if k in ENGINE_FIELDS and v is not None:
            _set_engine_field(vessel, k, v)
            continue
        if k not in VESSEL_FIELDS or v is None:
            continue
        try:
            v = VESSEL_FIELDS[k](v)
        except (TypeError, ValueError):
            raise http_error(422, "invalid", f"The value for “{k.replace('_', ' ')}” is not valid.") from None
        if k == "fuel":
            v = v.upper()
            if v not in FUELS:
                raise http_error(422, "fuel", "Fuel: choose between VLSFO, HSFO, MGO and LNG.")
        if k == "type":
            _choice(v, VESSEL_TYPES, "Type")
        if k == "eu_share" and not 0 <= v <= 1 or k == "sea_days_per_year" and not 1 <= v <= 365:
            raise http_error(422, "invalid", "The value is outside the possible limits.")
        if k == "name" and any(x.name.casefold() == v.casefold() and x.id != vessel.id for x in db.query(models.Vessel).all()):
            raise http_error(409, "duplicate", f"There is already a vessel called {v}.")
        setattr(vessel, k, v)
    db.flush()


def _set_engine_field(vessel: models.Vessel, key: str, value) -> None:
    try:
        value = ENGINE_FIELDS[key](value)
    except (TypeError, ValueError):
        raise http_error(422, "invalid", f"The value for “{key.replace('_', ' ')}” is not valid.") from None
    if key == "aux_fuel_pct" and not 0 <= value <= 40 or key == "lng_cycle" and value not in costs.METHANE_SLIP:
        raise http_error(422, "invalid", "The value is outside the possible limits.")
    vessel.engine.limits = {**vessel.engine.limits, key: value}


def delete_vessel(db: Session, vessel: models.Vessel) -> None:
    # Chat actions on this vessel close: there is nothing left to undo or confirm, and repeating them is not a duplicate
    now = clock.now_utc()
    for a in db.query(models.Action).filter(models.Action.vessel_id == vessel.id, models.Action.status.in_(("executed", "confirmed", "pending"))):
        a.operation_key, a.expires_at = None, now
        if a.status == "pending":
            a.status, a.result_code, a.decided_at, a.decided_by = "expired", "expired", now, "system"
    for t in (models.Measurement, models.NoonReport, models.Diagnosis, models.Intervention, models.Optimization, models.Saving, models.Report, models.VesselMessage):
        db.query(t).filter(t.vessel_id == vessel.id).delete(synchronize_session=False)
    db.delete(vessel)
    db.flush()


# ------------------------------------------------------------------------------------------------- engine data and limits


ENGINE_TEXT = {"maker": 48, "model": 64, "tc_model": 64}
ENGINE_NUMBERS = {"cylinders": (3, 20), "bore_mm": (150, 1100), "stroke_mm": (200, 3800), "mcr_kw": (300, 100_000), "mcr_rpm": (40, 1200), "tc_count": (1, 6)}
# limit → allowed range
LIMIT_NUMBERS = {"pmax": (60, 300), "pressure_rise": (10, 80), "t_before_tc": (300, 650), "tc_speed": (3000, 60_000), "nox": (1, 20),
                 "baseline_backpressure_mmh2o": (0, 1000), "aux_fuel_pct": (0, 40)}
NOX_TIERS = ("Tier I", "Tier II", "Tier III")
TEXT_LIMITS = {"nox_tier": NOX_TIERS, "iso_pmax_mode": ("adjusted", "unadjusted"), "lng_cycle": tuple(costs.METHANE_SLIP)}


def _number_in(data: dict, key: str, low: float, high: float) -> float:
    try:
        v = float(data[key])
    except (TypeError, ValueError):
        v = float("nan")
    if not low <= v <= high:
        raise http_error(422, key, f"{key.replace('_', ' ').capitalize()}: enter a number from {low:g} to {high:g}.")
    return v


def engine_changes(vessel: models.Vessel, data: dict) -> tuple[dict, dict, dict | None]:
    """Check the requested changes: (engine fields, limits, onboard offsets). Nothing is written."""
    engine, fields, limits, offsets = vessel.engine, {}, dict(vessel.engine.limits or {}), None
    group = {v.key: v for v in levers(data.get("maker") or engine.maker, data.get("control") or engine.control)}
    known = {*ENGINE_TEXT, *ENGINE_NUMBERS, *LIMIT_NUMBERS, *TEXT_LIMITS, "control", "firing_order", "technical_file_bounds", "technical_file_verified", "technical_file_ref", "current_adjustments"}
    if unknown := set(data) - known:
        raise http_error(422, "unknown_field", f"I do not know these engine data: {', '.join(sorted(unknown))}.")
    for k, v in data.items():
        if v is None or v == "":
            continue
        if k in ENGINE_TEXT:
            fields[k] = str(v).strip()[: ENGINE_TEXT[k]]
        elif k in ENGINE_NUMBERS:
            n = _number_in(data, k, *ENGINE_NUMBERS[k])
            fields[k] = n if k in ("mcr_kw", "mcr_rpm") else int(n)
        elif k in LIMIT_NUMBERS:
            limits[k] = _number_in(data, k, *LIMIT_NUMBERS[k])
        elif k in TEXT_LIMITS:
            if v not in TEXT_LIMITS[k]:
                raise http_error(422, k, f"{k.replace('_', ' ').capitalize()}: choose between {', '.join(TEXT_LIMITS[k])}.")
            limits[k] = v
        elif k == "control":
            if v not in ("electronic", "camshaft"):
                raise http_error(422, k, "Control: electronic or camshaft.")
            fields[k] = v
    cylinders = fields.get("cylinders", engine.cylinders)
    if data.get("firing_order"):
        order = [int(x) for x in data["firing_order"]]
        if sorted(order) != list(range(1, cylinders + 1)):
            raise http_error(422, "firing_order", f"Firing order: list each cylinder from 1 to {cylinders} once.")
        fields["firing_order"] = order
    if limits.get("pmax", 1e9) <= limits.get("pressure_rise", 0):
        raise http_error(422, "pressure_rise", "The pressure rise must be lower than the maximum peak pressure.")
    if (bounds := data.get("technical_file_bounds")) is not None:
        out = {}
        for key, pair in bounds.items():
            if key not in group:
                raise http_error(422, "technical_file_bounds", f"This engine has no setting called {key}.")
            low, high = float(pair[0]), float(pair[1])
            if not (low <= 0 <= high and group[key].min <= low and high <= group[key].max):
                raise http_error(422, "technical_file_bounds", f"{group[key].name}: give a range that includes 0, between {group[key].min:g} and {group[key].max:g}.")
            out[key] = [low, high]
        limits["technical_file_bounds"] = out
    if "technical_file_ref" in data:
        limits["technical_file_ref"] = str(data["technical_file_ref"] or "").strip()[:80]
    if "technical_file_verified" in data:
        limits["technical_file_verified"] = bool(data["technical_file_verified"])
        if limits["technical_file_verified"]:
            limits["limits_source"] = "technical_file"
    if (current := data.get("current_adjustments")) is not None:
        offsets = {}
        for key, v in current.items():
            if key not in group or not group[key].min <= float(v) <= group[key].max:
                raise http_error(422, "current_adjustments", f"The offset for {key} is not possible on this engine.")
            if float(v):
                offsets[key] = float(v)
    return fields, limits, offsets


def update_engine(db: Session, vessel: models.Vessel, data: dict) -> None:
    fields, limits, offsets = engine_changes(vessel, data)
    engine = vessel.engine
    reanalyse = any(limits.get(k) != (engine.limits or {}).get(k) for k in ("iso_pmax_mode", "baseline_backpressure_mmh2o"))
    for k, v in fields.items():
        setattr(engine, k, v)
    engine.limits = limits
    if offsets is not None:
        engine.adjustments = offsets
    db.flush()
    if reanalyse:
        M = models.Measurement
        if (latest := db.query(M).filter_by(vessel_id=vessel.id).order_by(M.taken_at.desc()).first()) is not None:
            analysis.record(db, vessel, latest)


# -------------------------------------------------------------------------------------------------- measurements by hand


MANUAL_KEYS = ("load", "power_kw", "rpm", "sfoc", "consumption", "pmax", "pcomp", "pscav", "t_exh", "t_before_tc", "t_after_tc", "tc_speed", "dp_cooler", "dp_filter",
               "backpressure", "t_scav", "t_air", "t_water", "p_ambient", "lcv")
_CONTEXT = {"load", "power_kw", "rpm", "t_air", "t_water", "p_ambient", "lcv"}


def add_measurement(db: Session, vessel: models.Vessel, data: dict) -> models.Measurement:
    from app.services import importer

    def number(x, key):
        try:
            return float(x)
        except (TypeError, ValueError):
            raise http_error(422, key, f"The value of {key.replace('_', ' ')} is not a number.") from None

    given = data.get("values") or {}
    values = {k: number(v, k) for k, v in given.items() if k in MANUAL_KEYS and v not in (None, "")}
    if any(v < 0 for k, v in values.items() if k not in ("t_air", "t_water")):
        raise http_error(422, "negative", "Values cannot be negative.")
    cylinders = []
    for row in data.get("cylinders") or []:
        c = {k: number(row[k], k) for k in ("pmax", "pcomp", "t_exh") if row.get(k) not in (None, "")}
        if c:
            cylinders.append({"n": int(row["n"]), **c})
    for k in ("pmax", "pcomp", "t_exh"):
        each = [c[k] for c in cylinders if k in c]
        if each and k not in values:
            values[k] = round(sum(each) / len(each), 2)
    if data.get("pscav_gauge") and values.get("pscav") is not None:
        values["pscav"] = round(values["pscav"] + 1.013, 3)
    if len(set(values) - _CONTEXT) < 2 or not ({"load", "power_kw"} & set(values)):
        raise http_error(422, "too_few", "Give the load or the power, and at least two engine readings.")
    if values.get("load", 0) > 1.5:
        values["load"] /= 100
    x = {"values": values}
    v, load = importer.complete(vessel.engine, x)
    try:
        when = datetime.fromisoformat(data["taken_at"]) if data.get("taken_at") else clock.now_utc()
    except ValueError:
        raise http_error(422, "taken_at", "The date is not valid.") from None
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    if when > clock.now_utc() + timedelta(days=1):
        raise http_error(422, "taken_at", "The date is in the future.")
    adjustments = data.get("adjustments")
    m = models.Measurement(id=analysis.new_id("mis"), vessel_id=vessel.id, taken_at=when, source="manual", file_name="", load=load, values=v, cylinders=cylinders,
                           adjustments={k: float(a) for k, a in adjustments.items() if float(a)} if adjustments is not None else dict(vessel.engine.adjustments or {}), created_at=clock.now_utc())
    db.add(m)
    db.flush()
    analysis.record(db, vessel, m)
    if x.get("warnings"):
        m.analysis = {**m.analysis, "warnings": m.analysis["warnings"] + x["warnings"]}
    return m


def measurement_or_404(db: Session, vessel: models.Vessel, measurement_id: str) -> models.Measurement:
    m = db.get(models.Measurement, measurement_id)
    if m is None or m.vessel_id != vessel.id:
        raise http_error(404, "not_found", "This measurement no longer exists.")
    return m


def flag_measurement(db: Session, vessel: models.Vessel, m: models.Measurement, flagged: bool, reason: str = "") -> None:
    if bool(m.flagged_unreliable) == flagged:
        return
    if flagged:
        analysis.recompute(db, vessel, m)
    m.flagged_unreliable, m.flag_reason = flagged, reason.strip()[:200] if flagged else None
    db.flush()
    analysis.record(db, vessel, m)


def delete_measurement(db: Session, vessel: models.Vessel, m: models.Measurement) -> None:
    if not m.flagged_unreliable:
        analysis.recompute(db, vessel, m)
    db.delete(m)
    db.flush()


# ----------------------------------------------------------------------------------------------------- reports and messages


def _n(v: float | None, dec: int = 0) -> str:
    return "—" if v is None else f"{v:,.{dec}f}".replace("-", "−")


def create_report(db: Session, vessel: models.Vessel | None) -> models.Report:
    p = views.prices(db)
    base = {"created_at": clock.now_utc().isoformat(), "prices": {k: p[k] for k in (*PRICE_SETTINGS, "price_date")}}
    if vessel is None:
        f = views.fleet(db)
        for v in f["vessels"]:
            v.pop("route", None)
        content = {**base, "fleet": f, "diagnoses": [views.diagnosis_dict(db, d, p=p) for d in views.active_diagnoses(db)], "interventions": views.interventions(db, open_only=True), "savings": views.savings(db, p=p)}
        title = f"Fleet report, {clock.long_date(clock.today(), with_year=True)}"
    else:
        d = views.detail(db, vessel)
        d.pop("route", None)
        last = views.optimizations(db, vessel.id, 1)
        content = {**base, "vessel": d, "trend": views.trend(db, vessel, "sfoc"), "interventions": views.interventions(db, vessel.id, open_only=True),
                   "optimization": {k: v for k, v in last[0].items() if k not in ("chart", "trials")} if last else None}
        title = f"{vessel.name}: engine report, {clock.long_date(clock.today(), with_year=True)}"
    r = models.Report(id=analysis.new_id("rap"), vessel_id=vessel.id if vessel else None, title=title, kind="vessel" if vessel else "fleet", content=content, created_at=clock.now_utc())
    db.add(r)
    db.flush()
    return r


def draft_message(db: Session, vessel: models.Vessel, *, topic: str = "status", text: str = "", diagnosis: models.Diagnosis | None = None,
                  optimization_run: models.Optimization | None = None) -> models.VesselMessage:
    """The text for the Chief Engineer. It stays a draft: NAVI sends nothing."""
    greeting = f"Dear {vessel.chief_engineer}," if vessel.chief_engineer else "Dear Chief Engineer,"
    if optimization_run is not None:
        o = views.optimization_dict(db, optimization_run)
        subject = f"{vessel.name}: new engine settings"
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(optimization.engineer_sheet(o), 1))
        body = (f"the engine data indicate that about {_n(o['saving_g_kwh'], 1)} g/kWh (±{_n(o['uncertainty_g_kwh'], 1)}) can be saved while staying within limits. "
                f"These are the steps:\n\n{steps}\n\nThe final decision is yours: if anything does not look right, do not proceed and let us know.")
    elif diagnosis is not None:
        d = views.diagnosis_dict(db, diagnosis, vessel)
        subject = f"{vessel.name}: {d['name'].lower()}"
        signs = "; ".join(f"{p['name']} {'+' if p['delta'] > 0 else ''}{_n(p['delta'], 1 if abs(p['delta']) < 10 else 0)} {p['unit']}" for p in d["evidence"][:4])
        body = (f"the latest measurement indicates: {d['name'].lower()} (model confidence {_n(d['confidence'] * 100)}%).\n\nSignals: {signs}.\n"
                f"Before acting: {d['check']}\nRemedy: {d['remedy']} ({d['location'].replace('_', ' ')}, {d['duration']}).\nWhen: {d['urgency']}.\n\nCould you confirm when you plan to do it?")
    elif text.strip():
        subject, body = f"{vessel.name}: message from the office", text.strip()
    else:
        r = views.summary(db, vessel)
        subject = f"{vessel.name}: engine status"
        listing = "\n".join(f"- {p['name']}" for p in r["problems"]) or "- no open problems"
        body = (f"this is the situation from the latest measurement.\n\nConsumption: {_n(r['sfoc'], 1)} g/kWh; the engine used {_n(r['sfoc_expected'], 1)} when new.\n\n"
                f"Open problems:\n{listing}\n\nCould you send us the next full measurement as soon as the sea is calm?")
    m = models.VesselMessage(id=analysis.new_id("msgb"), vessel_id=vessel.id, subject=subject[:200], body=f"{greeting}\n\n{body}\n\nThank you and best regards.", created_at=clock.now_utc())
    db.add(m)
    db.flush()
    return m
