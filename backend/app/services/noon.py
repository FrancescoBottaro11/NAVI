"""Noon reports from real vessels: recognise the file, import the days once, estimate the speed lost to the hull."""

from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app import clock, models
from app.errors import http_error
from app.physics import costs
from app.physics.curves import ShopCurve

# Order matters: the most specific first
_RULES = [
    ("total_fuel_t", r"total.*(fuel|cons)|fuel.*total|consumo totale"),
    ("consumption_t", r"(me|m/e|main engine).*(fuel|cons|foc)|fuel.*(me|main engine)\b|consumo (mp|motore)"),
    ("power_kw", r"(me|main engine)? ?power|potenza"),
    ("load", r"\bload\b|\bmcr\b|carico"),
    ("sea_hours", r"steaming|hours|ore di|\bore\b"),
    ("miles", r"distance|miles|miglia"),
    ("slip_pct", r"slip"),
    ("speed", r"speed|velocit"),
    ("wind_beaufort", r"beaufort|wind|\bbf\b|vento"),
    ("draft_m", r"draft|draught|pescaggio"),
    ("vessel", r"vessel|ship|\bnave\b"),
    ("day", r"date|\bday\b|\bdata\b|giorno"),
]
_COMPILED = [(k, re.compile(r)) for k, r in _RULES]
REFERENCE_LOAD = 0.75  # load at which the vessel makes its service speed (estimate)
ESTIMATED = "Speed loss estimated from the speed-power cube law (ISO 19030-3 approximation)."


def recognise(name: str) -> str | None:
    t = " ".join(str(name).replace("_", " ").replace("(", " ").replace(")", " ").lower().split())
    return next((k for k, rx in _COMPILED if rx.search(t)), None)


def header(rows: list[list]) -> int | None:
    """The row that makes this a noon-report file: a date, main engine fuel and distance or speed."""
    for i, r in enumerate(rows[:15]):
        found = {recognise(c) for c in r if isinstance(c, str)}
        if {"day", "consumption_t"} <= found and found & {"miles", "speed"}:
            return i
    return None


def parse(rows: list[list], t: int, number, when) -> dict:
    names = rows[t]
    understood = {j: k for j, n in enumerate(names) if n not in (None, "") and (k := recognise(str(n)))}
    days = []
    for r in rows[t + 1 :]:
        x: dict = {}
        for j, k in understood.items():
            cell = r[j] if j < len(r) else None
            if cell in (None, ""):
                continue
            if k == "day":
                d = when(cell)
                x[k] = d and d.date().isoformat()
            elif k == "vessel":
                x[k] = str(cell).strip()
            elif (n := number(cell)) is not None:
                x[k] = n
        if x.get("day") and x.get("consumption_t") is not None:
            days.append(x)
    if not days:
        raise http_error(422, "no_rows", "I recognise the noon-report columns, but find no rows with a date and main engine fuel.")
    columns = [{"column": str(names[j]), "as": k, "cylinder": None} for j, k in understood.items()]
    return {"kind": "noon", "noon": days, "measurements": [], "columns": columns, "ignored": [str(n) for j, n in enumerate(names) if j not in understood and n not in (None, "")], "notes": []}


def load_days(db: Session, vessel: models.Vessel, days: list[dict]) -> tuple[int, int, list[str]]:
    """(added, already there, problems)"""
    N = models.NoonReport
    have = {r[0] for r in db.query(N.day).filter_by(vessel_id=vessel.id)}
    curve, engine = ShopCurve(vessel.engine.shop_test), vessel.engine
    added, skipped, errors, estimated = 0, 0, [], False
    for n, x in enumerate(days, 1):
        if x.get("vessel") and x["vessel"].casefold() != vessel.name.casefold():
            errors.append(f"row {n}: belongs to vessel {x['vessel']}")
            continue
        day = date.fromisoformat(x["day"])
        if day > clock.today():
            errors.append(f"row {n}: the date is in the future")
            continue
        if day in have:
            skipped += 1
            continue
        hours = x.get("sea_hours", 24.0)
        speed = x.get("speed") or (x.get("miles", 0) / hours if hours else 0)
        load = x.get("load") or (x.get("power_kw", 0) / engine.mcr_kw)
        load = load / 100 if load > 1.5 else load
        if not (0 <= hours <= 25 and 0 <= speed <= 40 and 0 <= x["consumption_t"] <= 1000 and 0 <= load <= 1.15):
            errors.append(f"row {n}: a value is outside the possible limits")
            continue
        slip = x.get("slip_pct")
        if slip is None and vessel.speed_knots and speed > 3 and load > 0.2:
            slip, estimated = round((1 - speed / (vessel.speed_knots * (load / REFERENCE_LOAD) ** (1 / 3))) * 100, 2), True
        expected = 0.0
        if load > 0.1 and hours:
            expected = costs.tonnes_per_day(costs.actual_g_kwh(curve.at("sfoc", load) or 170, vessel.fuel), engine.mcr_kw * load) * hours / 24
        wind = x.get("wind_beaufort")
        db.add(N(
            vessel_id=vessel.id, day=day, sea_hours=hours, miles=round(x.get("miles", speed * hours), 1), speed=round(speed, 2), load=round(load, 3),
            consumption_t=x["consumption_t"], total_fuel_t=x.get("total_fuel_t"), draft_m=x.get("draft_m"), excess_t=round(max(x["consumption_t"] - expected, 0), 3) if expected else 0.0,
            wind_beaufort=int(wind) if wind is not None else None, slip_pct=slip,
        ))
        have.add(day)
        added += 1
    db.flush()
    if estimated:
        errors.append(ESTIMATED)
    return added, skipped, errors


HEADER = "date,vessel,steaming_hours,distance_nm,speed_kn,me_load,me_fuel_t,total_fuel_t,beaufort,draft_m,slip_pct"


def sample(vessel: models.Vessel, days: int = 45) -> str:
    """A file to try the import with: invented days, with the hull slowly fouling."""
    curve, engine, rows = ShopCurve(vessel.engine.shop_test), vessel.engine, [HEADER]
    for k in range(days, 0, -1):
        day = clock.today() - timedelta(days=k)
        slip = 1.5 + 6.0 * min(max((days - k - 5) / 10, 0), 1) + (k % 3 - 1) * 0.3
        fuel = costs.tonnes_per_day(curve.at("sfoc", 0.7) or 170, engine.mcr_kw * 0.7)
        speed = (vessel.speed_knots or 13.5) * (0.7 / REFERENCE_LOAD) ** (1 / 3) * (1 - slip / 100)
        rows.append(f"{day.isoformat()},{vessel.name},24,{speed * 24:.0f},{speed:.2f},70,{fuel:.1f},{fuel + 3:.1f},{3 + k % 2},,{slip:.1f}")
    return "\n".join(rows) + "\n"
