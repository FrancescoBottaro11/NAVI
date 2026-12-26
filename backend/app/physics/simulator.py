"""The simulated engine of the demo vessels: it plays the part of the real engine when there is none.

`Engine.simulation` holds how it "really" is (coefficients different from the twin, hidden faults). It never leaves this module:
neither the interface nor the model sees it. Everything it produces is marked as simulated.
"""

from __future__ import annotations

import math

import numpy as np

from app import models
from app.data.faults import CARDS
from app.physics import iso
from app.physics.channels import CHANNELS, QUANTITIES
from app.physics.curves import ShopCurve
from app.physics.diagnostics import SCALED
from app.physics.twin import Problem, effects, levers

NOISE = 0.35  # fraction of sigma: instruments are consistent with themselves, sigma covers more


def load_scale(curve: ShopCurve, load: float) -> float:
    high = curve.at("pscav", 0.75) or 1
    return float(np.clip((curve.at("pscav", load) or high) / high, 0.4, 1.4))


def _fault_shifts(sim: dict, scale: float) -> dict[str, float]:
    d = dict.fromkeys(CHANNELS, 0.0)
    rng = np.random.default_rng(int(sim.get("seed", 0)) + 99)
    distortion = {k: rng.normal(1.0, 0.08) for k in CHANNELS}  # no real fault follows its card to the letter
    for g in sim.get("faults", []):
        for k, v in CARDS[g["code"]].signature.items():
            d[k] += v * g["intensity"] * distortion[k] * (scale if k in SCALED else 1.0)
    return d


def true_state(engine: models.Engine, load: float, adjustments: dict) -> dict[str, float]:
    """True ISO values, without noise."""
    curve, sim = ShopCurve(engine.shop_test), engine.simulation or {}
    base = curve.all(load)
    d = _fault_shifts(sim, load_scale(curve, load))
    group = levers(engine.maker, engine.control)
    x = np.array([[float(adjustments.get(v.key, 0.0)) for v in group]])
    e = effects(x, group, load, base["pscav"], sim.get("coeff"), drift=min(d["pmax"], 0.0))
    out = dict(base)
    for k in CHANNELS:
        shift = d[k] + float(e[k][0] if k in e else 0.0)
        out[k] = base[k] * (1 + shift / 100) if QUANTITIES[k].relative else base[k] + shift
    out["nox"] = base["nox"] + float(e["nox"][0]) + 0.1 * d["pmax"]
    return out


def measure(engine: models.Engine, load: float, adjustments: dict, ambient_values: dict, seed: int) -> tuple[dict, list[dict]]:
    """What the instruments on board would read: (values, cylinders)."""
    rng = np.random.default_rng(seed)
    true = true_state(engine, load, adjustments)
    for k in CHANNELS:
        s = QUANTITIES[k].sigma * NOISE
        true[k] += rng.normal(0, s) * (true[k] / 100 if QUANTITIES[k].relative else 1.0)
    read = iso.from_iso({k: true[k] for k in CHANNELS}, ambient_values, adjusted=iso.uses_adjusted_pmax(engine), backpressure_offset=iso.structural_backpressure(engine))
    fixed = np.random.default_rng(int((engine.simulation or {}).get("seed", 0)) + 7)
    cylinders = []
    for n in range(1, engine.cylinders + 1):
        c = {
            "n": n, "pmax": read["pmax"] + fixed.normal(0, 0.5) + rng.normal(0, 0.35), "pcomp": read["pcomp"] + fixed.normal(0, 0.4) + rng.normal(0, 0.3),
            "t_exh": read["t_exh"] + fixed.normal(0, 3) + rng.normal(0, 1.5),
        }
        for g in (engine.simulation or {}).get("faults", []):
            if g.get("cylinder") == n:
                for k, v in (CARDS[g["code"]].cylinder_signature or {}).items():
                    c[k] += v * g["intensity"]
        cylinders.append({k: round(v, 1) if k != "n" else v for k, v in c.items()})
    power = engine.mcr_kw * load
    # averages from the cylinders, as real instruments do
    for k in ("pmax", "pcomp", "t_exh"):
        read[k] = float(np.mean([c[k] for c in cylinders]))
    values = {k: round(float(v), 3 if k == "pscav" else 2) for k, v in read.items()}
    values |= {"power_kw": round(power), "rpm": round(engine.mcr_rpm * load ** (1 / 3), 1), "fuel_kg_h": round(read["sfoc"] * power / 1000, 1)}
    return values, cylinders


def evaluator(engine: models.Engine, problem: Problem, seed: int):
    """The on-board trial for the optimiser: an averaged before/after pair, so less noisy than a single reading."""
    rng = np.random.default_rng(seed)
    ref = true_state(engine, problem.load, {})

    def f(x: np.ndarray):
        v = true_state(engine, problem.load, problem.as_dict(x))
        e = {k: np.array([v[k] - ref[k]]) for k in ("sfoc", "pmax", "pcomp", "nox", "t_before_tc")}
        e["tc_speed"] = np.array([(v["tc_speed"] / ref["tc_speed"] - 1) * 100])
        y, c = problem.from_effects(e)
        return float(np.ravel(y)[0]) + rng.normal(0, 0.18), {k.key: float(np.ravel(c[k.key])[0]) + rng.normal(0, k.noise) for k in problem.constraints}

    return f


def ambient(day_of_year: int, lat: float, seed: int) -> dict:
    """Air and sea water by latitude and season."""
    rng = np.random.default_rng(seed)
    season = math.cos((day_of_year - 200) / 365 * 2 * math.pi) * (1 if lat >= 0 else -1)
    water = 29 - 0.32 * max(abs(lat) - 8, 0) + season * min(abs(lat), 45) * 0.12
    return {
        "t_water": round(float(np.clip(water + rng.normal(0, 1), 5, 32)), 1), "t_air": round(float(np.clip(water + 6 + rng.normal(0, 2), 12, 43)), 1),
        "p_ambient": round(float(1012 + rng.normal(0, 5))),
    }
