"""The demo fleet: eight invented vessels with a year of simulated data. No vessel, person or measurement is real.

Powers and speeds are those of engines that exist; the shop-test curves are SYNTHETIC, shaped like real ones (docs/SOURCES.md).
Dates are relative to today and seeds are fixed: the history is always the same.
"""

from __future__ import annotations

from datetime import timedelta
from math import hypot

import numpy as np
from sqlalchemy.orm import Session

from app import clock, models
from app.physics import costs, simulator

LOADS = (0.25, 0.5, 0.75, 0.85, 1.0)
_SHAPE = {
    "pmax": (0.55, 0.74, 0.92, 0.965, 1.0), "pcomp": (0.42, 0.65, 0.86, 0.92, 1.0), "pscav": (0.36, 0.54, 0.77, 0.86, 1.0),
    "tc_speed": (0.47, 0.74, 0.91, 0.95, 1.0),
}
_ABSOLUTE = {
    "t_exh": (252, 268, 292, 306, 345), "t_before_tc": (290, 322, 350, 366, 415), "t_after_tc": (228, 222, 214, 218, 246),
    "dp_cooler": (40, 95, 160, 185, 225), "dp_filter": (14, 38, 72, 86, 112), "dt_cooler": (3, 5, 8, 9.5, 12),
    "backpressure": (40, 105, 195, 235, 300), "fuel_index": (39, 60, 80, 89, 101), "nox": (15.2, 14.6, 13.4, 13.1, 12.2),
}
_SFOC = (8.6, 1.4, 0.0, 0.6, 4.2)  # g/kWh above the best point


def shop_test(mcr_kw: float, rpm: float, sfoc75: float, pmax: float, pcomp: float, pscav: float, turbo: float, camshaft: bool = False) -> list[dict]:
    points = []
    for i, c in enumerate(LOADS):
        p = {"load": c, "power_kw": round(mcr_kw * c), "rpm": round(rpm * c ** (1 / 3), 1), "sfoc": round(sfoc75 + _SFOC[i], 1)}
        p |= {"pmax": round(pmax * _SHAPE["pmax"][i], 1), "pcomp": round(pcomp * _SHAPE["pcomp"][i], 1), "pscav": round(pscav * _SHAPE["pscav"][i], 2), "tc_speed": round(turbo * _SHAPE["tc_speed"][i])}
        p |= {k: v[i] for k, v in _ABSOLUTE.items()}
        if camshaft:  # camshaft engines keep about 30 bar between compression and firing
            p["pmax"] = round(min(p["pcomp"] + 30, pmax), 1)
            p["nox"] = round(p["nox"] + 1.8, 1)
        points.append(p)
    return points


def limits(pmax: float, turbo: float, *, pressure_rise: float = 40, nox: float = 14.4) -> dict:
    """`nox`: MARPOL Annex VI Reg. 13 below 130 rpm, 14.4 g/kWh for Tier II and 17.0 for Tier I."""
    return {"pmax": round(pmax + 4), "pressure_rise": pressure_rise, "t_before_tc": 420, "tc_speed": round(turbo * 1.04), "nox": nox}


_VESSELS = [
    dict(name="Libeccio", type="container_ship", year=2014, dwt=142_000, speed=16.5, fuel="VLSFO", days=265, eu=0.5, chief="Marta Rinaldi", load=0.58,
         route_name="Rotterdam → Singapore", at=0.42,
         route=[[4, 52], [1.5, 51], [-5.5, 48.8], [-10, 43.5], [-10, 37], [-5.6, 35.95], [3, 37.6], [11, 37.4], [16, 35.8], [25, 34], [32.4, 31.6], [32.6, 29.6], [34.8, 26.5], [39, 20], [42.8, 13.6], [43.5, 12.4], [51, 12.8], [60, 10.5], [73, 7], [80.5, 5.6], [92, 6], [97.5, 5.2], [101, 2.7], [103.8, 1.2]],
         engine=("MAN B&W", "10S90ME-C9", 10, 900, 3260, 51_070, 84, "electronic", "ABB A185-L", 3, [1, 8, 7, 3, 5, 9, 4, 2, 10, 6]), curve=(165.0, 178, 160, 4.2, 11_200),
         faults=[("fouled_air_cooler", 2.3, 9, None)], seed=11),
    dict(name="Scirocco", type="bulk_carrier", year=2018, dwt=208_000, speed=13.6, fuel="VLSFO", days=280, eu=0.0, chief="Paolo Ferri", load=0.70,
         route_name="Tubarão → Qingdao", at=0.61,
         route=[[-40, -20.4], [-30, -26], [-10, -33], [8, -36.5], [20, -36.8], [40, -32], [65, -22], [90, -10], [104, -7], [105.6, -5.9], [107.5, -4], [108.5, 0], [110, 8], [115, 17], [119.5, 23.5], [123, 30], [122.5, 35], [120.5, 36]],
         engine=("MAN B&W", "6G70ME-C9", 6, 700, 3256, 16_800, 77, "electronic", "MAN TCA77", 2, [1, 5, 3, 4, 2, 6]), curve=(163.5, 180, 155, 4.1, 16_200),
         faults=[("retarded_injection", 0.95, 7, None)], seed=23),
    dict(name="Maestrale", type="oil_tanker", year=2016, dwt=49_900, speed=12.8, fuel="MGO", days=235, eu=1.0, chief="Ilaria Conti", load=0.72,
         route_name="Augusta → Fos", at=0.55, route=[[15.3, 37.1], [15.7, 37.9], [15.6, 38.3], [14.5, 38.9], [12, 39.6], [9.6, 41.3], [8, 41.9], [6, 42.7], [4.9, 43.3]],
         engine=("MAN B&W", "6S50ME-C8", 6, 500, 2000, 8_500, 119, "electronic", "MAN TCA55", 1, [1, 5, 3, 4, 2, 6]), curve=(168.5, 176, 152, 3.9, 20_500),
         faults=[("worn_injector", 1.25, 3, 4)], seed=37),
    dict(name="Tramontana", type="oil_tanker", year=2015, dwt=299_000, speed=12.4, fuel="HSFO", days=270, eu=0.0, chief="Sergio Neri", load=0.62,
         route_name="Ras Tanura → Ningbo", at=0.34,
         route=[[50.2, 26.8], [53, 26], [56.5, 26.5], [57.2, 25.2], [61, 23], [68, 14], [76, 7.5], [80.5, 5.6], [92, 6], [97.5, 5.2], [101, 2.7], [104.3, 1.3], [106, 4], [110, 9], [115, 17], [119.5, 23.5], [122.8, 29.2]],
         engine=("MAN B&W", "7S80ME-C9", 7, 800, 3450, 25_190, 72, "electronic", "ABB A270-L", 2, [1, 7, 2, 5, 4, 3, 6]), curve=(162.0, 171, 148, 3.95, 16_000),
         faults=[("fouled_turbine", 1.25, 6, None)], seed=41),
    dict(name="Grecale", type="bulk_carrier", year=2017, dwt=81_800, speed=13.2, fuel="VLSFO", days=255, eu=0.25, chief="Anna Greco", load=0.70,
         route_name="Santos → Rotterdam", at=0.48, route=[[-46.2, -24.2], [-41, -23.8], [-37, -18], [-33.8, -8], [-31, -2], [-25, 10], [-20, 22], [-15, 35], [-10.5, 43.5], [-5.8, 48.7], [1.5, 50.9], [4, 52]],
         engine=("MAN B&W", "5S60ME-C8", 5, 600, 2400, 9_800, 97, "electronic", "MAN TCA66", 1, [1, 4, 3, 2, 5]), curve=(166.0, 177, 152, 3.9, 17_800),
         faults=[], slip=7.6, seed=53),
    dict(name="Levante", type="container_ship", year=2017, dwt=34_500, speed=16.8, fuel="VLSFO", days=250, eu=0.7, chief="Luca Moretti", load=0.68,
         route_name="Valencia → New York", at=0.67, route=[[-0.2, 39.4], [-0.3, 37.6], [-3, 36.2], [-5.6, 35.95], [-9.5, 36.3], [-25, 38.5], [-45, 40], [-62, 40.5], [-73.5, 40.4]],
         engine=("MAN B&W", "7S60ME-C8", 7, 600, 2400, 15_600, 105, "electronic", "ABB A175-L", 2, [1, 7, 2, 5, 4, 3, 6]), curve=(167.0, 178, 154, 4.0, 18_400),
         faults=[], solved=("high_backpressure", 1.3, 8, 4), seed=61),
    dict(name="Ostro", type="chemical_tanker", year=2006, dwt=46_200, speed=12.6, fuel="HSFO", days=225, eu=0.0, chief="Davide Longo", load=0.74,
         route_name="Houston → Lagos", at=0.52, route=[[-94.6, 29.2], [-90, 27], [-84, 24.2], [-80, 24.8], [-74, 24], [-60, 21], [-40, 15], [-22, 8], [-12, 5], [-4, 4], [3.3, 6.2]],
         engine=("MAN B&W", "6S50MC-C7", 6, 500, 2000, 9_480, 127, "camshaft", "MAN NA57/T9", 1, [1, 5, 3, 4, 2, 6]), curve=(171.5, 151, 122, 3.55, 15_800),
         faults=[("worn_piston_rings", 1.2, 8, 2), ("worn_piston_rings", 1.0, 6, 5)], seed=73),
    dict(name="Ponente", type="bulk_carrier", year=2020, dwt=180_500, speed=13.8, fuel="VLSFO", days=275, eu=0.0, chief="Chiara Villa", load=0.68,
         route_name="Port Hedland → Kashima", at=0.38, route=[[118.4, -20], [117, -14], [116, -9.2], [118.8, -4], [119.5, 1.5], [122.5, 5], [126.5, 6.5], [130, 14], [136, 25], [141, 34.8], [141, 35.9]],
         engine=("WinGD", "6X72-B", 6, 720, 3086, 15_900, 76, "electronic", "ABB A175-L", 2, [1, 5, 3, 4, 2, 6]), curve=(164.0, 178, 153, 4.05, 18_700),
         faults=[("power_sensor_fault", 1.15, 1, None)], seed=89),
]

NAMES = {d["name"].casefold() for d in _VESSELS}


def _coeff(seed: int) -> dict:
    """How the engine really is: close to the twin, never equal."""
    from app.physics.twin import COEFFICIENTS

    rng = np.random.default_rng(seed)
    return {k: float(v * rng.uniform(0.8, 1.22)) for k, v in COEFFICIENTS.items()}


def _position(route: list, t: float) -> tuple[float, float]:
    lengths = [hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(route, route[1:])]
    s = t * sum(lengths)
    for (a, b), d in zip(zip(route, route[1:]), lengths):
        if s <= d:
            return a[0] + (b[0] - a[0]) * s / d, a[1] + (b[1] - a[1]) * s / d
        s -= d
    return tuple(route[-1])


def set_defaults(db: Session) -> None:
    for k, v in costs.DEFAULTS.items():
        if db.get(models.Setting, k) is None:
            db.add(models.Setting(key=k, value={"v": v}, updated_at=clock.now_utc()))
    db.flush()


def load(db: Session, beside_real: bool = False) -> None:
    """Create the fleet only if the database has no vessels, or beside the real ones on a demo reset."""
    set_defaults(db)
    if db.query(models.Vessel).filter_by(is_demo=True).count() or (not beside_real and db.query(models.Vessel).count()):
        db.commit()
        return
    now = clock.now_utc()
    for d in _VESSELS:
        vessel = models.Vessel(
            id=d["name"].lower(), name=d["name"], type=d["type"], year=d["year"], dwt=d["dwt"], route_name=d["route_name"], route=d["route"], progress=d["at"],
            speed_knots=d["speed"], fuel=d["fuel"], sea_days_per_year=d["days"], eu_share=d["eu"], chief_engineer=d["chief"], is_demo=True, created_at=now,
        )
        maker, model, cyl, bore, stroke, mcr, rpm, control, tc, tc_count, order = d["engine"]
        sfoc75, pmax, pcomp, pscav, tc_rpm = d["curve"]
        camshaft = control == "camshaft"
        engine = models.Engine(
            id=f"mot_{vessel.id}", vessel_id=vessel.id, maker=maker, model=model, cylinders=cyl, bore_mm=bore, stroke_mm=stroke, mcr_kw=mcr, mcr_rpm=rpm, control=control,
            tc_model=tc, tc_count=tc_count, firing_order=order, shop_test=shop_test(mcr, rpm, sfoc75, pmax, pcomp, pscav, tc_rpm, camshaft),
            limits=limits(pmax, tc_rpm, pressure_rise=35 if camshaft else 40, nox=17.0 if d["year"] < 2011 else 14.4) | {"limits_source": "demo", "technical_file_verified": True}, adjustments={}, simulation={"seed": d["seed"], "coeff": _coeff(d["seed"]), "faults": []},
        )
        vessel.engine = engine
        db.add(vessel)
        db.flush()
        _history(db, vessel, engine, d, now)
    db.commit()


def _faults_at(d: dict, months_ago: float) -> list[dict]:
    """How the faults grew: from when they appeared until today."""
    out = []
    for code, intensity, born, cylinder in d["faults"]:
        age = born - months_ago
        if age <= 0:
            continue
        share = 1.0 if born <= 1 else float(np.clip(age / born, 0, 1)) ** 0.8
        out.append({"code": code, "intensity": round(intensity * share, 3), "cylinder": cylinder})
    if d.get("solved"):
        code, intensity, born, fixed = d["solved"]
        if fixed < months_ago < born:
            out.append({"code": code, "intensity": round(intensity * (born - months_ago) / (born - fixed), 3), "cylinder": None})
    return out


def _history(db: Session, vessel: models.Vessel, engine: models.Engine, d: dict, now) -> None:
    from app.services import analysis

    rng = np.random.default_rng(d["seed"])
    months = [11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0.1]
    solved = None
    for i, ago in enumerate(months):
        when = now - timedelta(days=ago * 30.4 + (0 if ago < 1 else float(rng.uniform(-3, 3))), hours=float(rng.uniform(0, 8)))
        load_ = d["load"] if i == len(months) - 1 else float(np.clip(d["load"] + rng.normal(0, 0.035), 0.45, 0.88))
        engine.simulation = {**engine.simulation, "faults": _faults_at(d, ago)}
        lat = _position(d["route"], (d["at"] + i * 0.37) % 1)[1]
        amb = simulator.ambient(when.timetuple().tm_yday, lat, d["seed"] * 100 + i) | {"lcv": float(costs.LCV[d["fuel"]] + round(rng.normal(0, 60)))}
        v, cyl = simulator.measure(engine, load_, {}, amb, d["seed"] * 1000 + i)
        m = models.Measurement(id=f"mis_{vessel.id}_{i:02d}", vessel_id=vessel.id, taken_at=when, source="demo", load=round(load_, 3), values=v, cylinders=cyl, adjustments={}, created_at=when)
        db.add(m)
        db.flush()
        if d.get("solved") and ago == d["solved"][3] and solved is None:  # the job done between the two measurements
            solved = db.query(models.Diagnosis).filter_by(vessel_id=vessel.id, status="open").first()
            if solved is not None:
                db.add(models.Intervention(
                    id=f"int_{vessel.id}_01", vessel_id=vessel.id, diagnosis_id=solved.id, title="Exhaust gas boiler wash", description="Done in port in Valencia.",
                    priority="high", location="in_port", status="done", created_at=when - timedelta(days=30), completed_at=when - timedelta(days=8),
                ))
                db.flush()
        analysis.record(db, vessel, m, when=when)
    _noon_reports(db, vessel, engine, d, now, rng)


def _noon_reports(db: Session, vessel: models.Vessel, engine: models.Engine, d: dict, now, rng) -> None:
    """One report for every day at sea: distance, consumption, excess, hull speed loss."""
    from app.physics.curves import ShopCurve
    from app.services import analysis

    curve = ShopCurve(engine.shop_test)
    measurements = db.query(models.Measurement).filter_by(vessel_id=vessel.id).order_by(models.Measurement.taken_at).all()
    times = np.array([x.taken_at.timestamp() for x in measurements])
    excess = np.array([x.analysis.get("excess_g", 0.0) for x in measurements])
    final = d.get("slip", 2.5)
    today = clock.today()
    for n in range(330, 0, -1):
        if (n + d["seed"]) % 17 in (0, 1, 2, 3):  # in port
            continue
        day = today - timedelta(days=n)
        wind = int(np.clip(rng.gamma(4, 0.95), 1, 9))
        load_ = float(np.clip(d["load"] + rng.normal(0, 0.03), 0.4, 0.9))
        t = (now - timedelta(days=n)).timestamp()
        g = float(np.interp(t, times, excess))
        slip = float(max(0.3, 1.2 + (final - 1.2) * ((330 - n) / 330) ** 1.3 + rng.normal(0, 0.55)))
        speed = d["speed"] * (load_ / d["load"]) ** (1 / 3) * (1 - slip / 100) * (1 - 0.012 * max(wind - 4, 0))
        power = engine.mcr_kw * load_
        db.add(models.NoonReport(
            vessel_id=vessel.id, day=day, sea_hours=24, miles=round(speed * 24, 1), speed=round(speed, 2), load=round(load_, 3),
            consumption_t=round(costs.tonnes_per_day(costs.actual_g_kwh((curve.at("sfoc", load_) or 170) + g, vessel.fuel), power) + rng.normal(0, 0.15), 2),
            excess_t=round(costs.tonnes_per_day(costs.actual_g_kwh(g, vessel.fuel), power), 3), wind_beaufort=wind, slip_pct=round(slip, 2),
        ))
    # Hull: only the speed sees it, not the engine
    if final > 6:
        analysis.check_hull(db, vessel, clock.now_utc())
    db.flush()
