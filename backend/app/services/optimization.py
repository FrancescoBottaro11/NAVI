"""Engine settings: find the best ones, try one on paper, apply them, check that the saving arrived."""

from __future__ import annotations

import numpy as np
from sqlalchemy.orm import Session

from app import clock, models
from app.errors import http_error
from app.physics import simulator
from app.physics.curves import ShopCurve
from app.physics.optimizer import Search, Trial, optimize
from app.physics.twin import CONSTRAINT_NAMES, Problem, effects
from app.services import analysis
from app.services.views import active_diagnoses, fault_name, latest_measurement

NOISE, SCALE = 0.2, 0.8
CORE = ("sfoc", "pmax", "pcomp", "pscav", "t_before_tc")
# Problems that a setting change addresses, or that are outside the engine
NOT_A_REPAIR = ("retarded_injection", "unbalanced_cylinder", "fouled_hull")


def problem(engine: models.Engine, m: models.Measurement, load: float | None = None) -> Problem:
    """Today's state, brought back to zero settings and to the requested load (deviations stay those measured)."""
    load = load or m.load
    curve = ShopCurve(engine.shop_test)
    base = curve.all(load)
    dev = m.analysis["deviations"]
    state = dict(base)
    for k in CORE:
        state[k] = base[k] + dev.get(k, 0.0)
    build = lambda: Problem(maker=engine.maker, control=engine.control, curve=curve, limits=engine.limits, load=load, state=state)
    p = build()
    if m.adjustments:
        e = effects(p.vector(m.adjustments)[None], p.group, load, base["pscav"], drift=p.drift)
        for k in CORE:
            state[k] -= float(e[k][0])
        p = build()
    state.setdefault("nox", base.get("nox", 13.0))
    return p


def ready(db: Session, vessel: models.Vessel) -> models.Measurement:
    m = latest_measurement(db, vessel.id)
    if m is None:
        raise http_error(409, "no_measurements", f"There is no measurement for {vessel.name} yet: without one I cannot calculate settings.")
    if not m.analysis.get("reliable"):
        raise http_error(409, "unreliable_measurement", f"The latest measurement of {vessel.name} is not reliable: the instrument must be checked first, otherwise I would optimise a wrong number.")
    if any(m.analysis.get("deviations", {}).get(k) is None for k in CORE):
        raise http_error(409, "incomplete_measurement", f"The latest measurement of {vessel.name} lacks values needed to stay within the engine limits (pressures or temperature before the turbine).")
    return m


def caveats(db: Session, vessel: models.Vessel) -> list[str]:
    faults = [d for d in active_diagnoses(db, vessel.id) if d.fault not in NOT_A_REPAIR]
    out = [f"There is also a problem to repair: {fault_name(faults[0]).lower()}. A setting change will not fix it."] if faults else []
    if not vessel.engine.limits.get("nox"):
        out.append("The NOx limit from the technical file has not been entered: check it before changing settings.")
    return out


def _chart(r: Search, recommended: np.ndarray, baseline: np.ndarray) -> dict:
    """The grid of the engine chart: predicted consumption and confidence over the two settings that matter most."""
    n = 45
    if r.d == 1:
        x = np.linspace(r.lo[0], r.lo[0] + r.span[0], 61)[:, None]
        m, s = r.gp.predict(r.unit(x))
        p = r.confidence(r.unit(x))
        return {"axes": [r.variables[0].key], "x": x[:, 0].round(2).tolist(), "sfoc": m.round(2).tolist(), "uncertainty": s.round(2).tolist(), "confidence": p.round(3).tolist()}

    def swing(j: int) -> float:
        at = lambda v: r.gp.predict(r.unit(np.where(np.arange(r.d) == j, v, recommended)))[0][0]
        return abs(at(r.lo + r.span) - at(r.lo))

    swings = [swing(j) for j in range(r.d)]
    a, b = 0, max(range(1, r.d), key=lambda j: swings[j] + (10 if recommended[j] != baseline[j] else 0))
    xs, ys = (np.linspace(r.lo[j], r.lo[j] + r.span[j], n) for j in (a, b))
    gx, gy = np.meshgrid(xs, ys)
    pt = np.tile(recommended, (n * n, 1))
    pt[:, a], pt[:, b] = gx.ravel(), gy.ravel()
    m, _ = r.gp.predict(r.unit(pt))
    p = r.confidence(r.unit(pt))
    return {"axes": [r.variables[a].key, r.variables[b].key], "x": xs.round(3).tolist(), "y": ys.round(3).tolist(), "sfoc": m.reshape(n, n).round(2).tolist(), "confidence": p.reshape(n, n).round(3).tolist()}


def calculate(db: Session, vessel: models.Vessel, load: float | None = None) -> models.Optimization:
    """Demo vessel: trials run on the simulated engine. Real vessel: learn from the measurements already taken and propose the next trial."""
    m, engine = ready(db, vessel), vessel.engine
    p = problem(engine, m, load)
    baseline = p.vector(engine.adjustments or {})
    seed = int((engine.simulation or {}).get("seed", 1)) * 31 + db.query(models.Optimization).filter_by(vessel_id=vessel.id).count()
    if vessel.is_demo:
        r = optimize(p.variables, p.constraints, p.physics, simulator.evaluator(engine, p, seed), baseline, noise=NOISE, scale=SCALE, seed=seed)
        search, trials, recommended, g, unc, safe = r.search, r.trials, r.recommended, r.saving, r.uncertainty, r.confidence
        mode = "trials"
    else:
        search = Search(p.variables, p.constraints, p.physics, noise=0.6, scale=1.2, seed=seed)
        M = models.Measurement
        for x in db.query(M).filter_by(vessel_id=vessel.id).order_by(M.taken_at).all():
            if abs(x.load - p.load) < 0.08 and x.analysis.get("reliable") and all(x.analysis["deviations"].get(k) is not None for k in ("sfoc", "pmax", "pcomp", "t_before_tc")):
                v = p.vector(x.adjustments or {})
                _, c = p.physics(v[None])
                search.trials.append(Trial(v, (p.curve.at("sfoc", p.load) or 0) + x.analysis["deviations"]["sfoc"], {k: float(q[0]) for k, q in c.items()}, "measurement"))
        search.learn(optimize=False)
        choice = search.next_trial(1)
        recommended = choice[0] if choice and choice[1] > 0.05 else baseline
        trials, mode = search.trials, "plan"
        d, unc = search.gp.difference(search.unit(baseline), search.unit(recommended))
        g, safe = -d, float(search.confidence(search.unit(recommended))[0])
    u = search.unit(recommended)
    constraints = []
    for c in p.constraints:
        before, after = (float(search.gp_constraints[c.key].predict(z)[0][0]) for z in (search.unit(baseline), u))
        constraints.append({"key": c.key, "name": CONSTRAINT_NAMES[c.key][0], "unit": CONSTRAINT_NAMES[c.key][1], "limit": c.limit, "before": round(before, 1), "after": round(after, 1)})
    o = models.Optimization(
        id=analysis.new_id("ott"), vessel_id=vessel.id, measurement_id=m.id, load=round(p.load, 3), baseline=p.as_dict(baseline), recommended=p.as_dict(recommended),
        trials=[{"x": p.as_dict(t.x), "sfoc": round(t.objective, 2), "ok": t.feasible(p.constraints), "kind": t.kind, "expected": round(t.expected, 2) if t.expected is not None else None} for t in trials],
        constraints=constraints, chart={**_chart(search, np.asarray(recommended), baseline), "mode": mode, "advice_confidence": round(safe, 3), "warnings": caveats(db, vessel)},
        saving_g_kwh=round(max(g, 0.0), 2), uncertainty_g_kwh=round(unc, 2), created_at=clock.now_utc(),
    )
    db.add(o)
    db.flush()
    return o


def simulate(db: Session, vessel: models.Vessel, choice: dict, load: float | None = None) -> dict:
    """"What if I raise Pmax by 4 bar?": the twin answers, touching nothing."""
    m = ready(db, vessel)
    p = problem(vessel.engine, m, load)
    known = {v.key: v for v in p.group}
    if unknown := set(choice) - set(known):
        raise http_error(422, "unknown_lever", f"The engine of {vessel.name} does not have this setting: {', '.join(unknown)}. You can change: " + ", ".join(v.name for v in p.group) + ".")
    for k, v in choice.items():
        lever = known[k]
        if not lever.min <= v <= lever.max:
            raise http_error(422, "out_of_range", f"{lever.name}: the range is {lever.min:g} to {lever.max:g} {lever.unit}".strip() + ".")
    now = p.vector(vessel.engine.adjustments or {})
    new = p.vector({**(vessel.engine.adjustments or {}), **choice})
    y, c = p.physics(np.array([now, new]))
    constraints = [{"key": x.key, "name": CONSTRAINT_NAMES[x.key][0], "unit": CONSTRAINT_NAMES[x.key][1], "limit": x.limit, "before": round(float(c[x.key][0]), 1), "after": round(float(c[x.key][1]), 1), "ok": bool(c[x.key][1] <= x.limit)} for x in p.constraints]
    return {"vessel_id": vessel.id, "vessel": vessel.name, "load": p.load, "from": p.as_dict(now), "to": p.as_dict(new), "delta_g_kwh": round(float(y[1] - y[0]), 2), "constraints": constraints, "within_limits": all(v["ok"] for v in constraints), "uncertainty_g_kwh": 0.8}


def engineer_sheet(o: dict) -> list[str]:
    """The steps for the people on board."""
    steps = [f"Calm sea and load steady at {o['load'] * 100:.0f}% for at least an hour. Take a full measurement before starting."]
    for v in o["adjustments"]:
        if v["from"] == v["to"]:
            continue
        stride = {"pmax": 3, "vit": 3, "compression_ratio": 0.5, "exhaust_open": 0.5, "injection_timing": 0.5, "exhaust_close": 1}.get(v["key"], 1)
        n = max(1, int(np.ceil(abs(v["to"] - v["from"]) / stride - 1e-9)))
        stages = [v["from"] + (v["to"] - v["from"]) * i / n for i in range(1, n + 1)]
        text = " → ".join(f"{t:+.1f}" for t in stages)
        steps.append(f"{v['name']}: {text} {v['unit']}".rstrip() + f" ({v['location']})." + (" Wait 20 minutes and check the limits at every step." if n > 1 else ""))
    steps += [
        "Stop and go back to the previous value if a limit is exceeded or a cylinder strays by more than 3 bar.",
        "Repeat the full measurement at the same load and check peak pressure again at high load.",
        "Check that the new values are within the NOx technical file and write them in the engine parameter record.",
    ]
    return steps


def apply(db: Session, o: models.Optimization) -> tuple[models.Optimization, models.Measurement | None]:
    """Record the setting as made on board. NAVI does not control the engine: for demo vessels it also simulates the check measurement."""
    vessel = db.get(models.Vessel, o.vessel_id)
    vessel.engine.adjustments = {k: v for k, v in o.recommended.items() if v}
    o.status, o.applied_at = "applied", clock.now_utc()
    db.flush()
    return o, analysis.simulate_measurement(db, vessel, reason="Check measurement after the new setting (simulated)") if vessel.is_demo else None
