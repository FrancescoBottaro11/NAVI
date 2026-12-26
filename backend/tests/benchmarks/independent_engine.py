"""A quasi-steady two-stroke engine model, written independently of NAVI's fault cards and digital twin.

Faults change physical parameters (efficiencies, flow resistances, injection timing, cylinder leakage), and the readings
follow from a turbocharger power balance, a cooler and a simple cylinder cycle. Nothing here imports `app.data.faults` or
`app.physics.twin`: agreement between this model and the diagnosis is therefore not built in. It is still a model, not an
engine: results on it say nothing certain about real vessels.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

CYLINDERS = 6
MCR_KW, MCR_RPM = 12_000.0, 95.0
K_AIR, K_GAS = 0.286, 0.26  # (gamma-1)/gamma for air and exhaust gas
# One standard deviation of field noise per reading
NOISE = {"sfoc": 1.0, "pmax": 1.3, "pcomp": 1.3, "pscav": 0.035, "t_exh": 5.0, "t_before_tc": 5.5, "t_after_tc": 4.5, "tc_speed": 90.0, "dp_cooler": 13.0, "dp_filter": 10.0,
         "dt_cooler": 1.2, "backpressure": 16.0, "t_scav": 0.6}
CYL_NOISE = {"pmax": 0.6, "pcomp": 0.5, "t_exh": 3.0}


@dataclass(frozen=True)
class Condition:
    """The health of the engine: 1.0 and 0.0 mean as new."""

    eta_c: float = 1.0  # compressor efficiency, relative
    eta_t: float = 1.0  # turbine efficiency, relative
    nozzle: float = 1.0  # turbine nozzle area, relative
    cooler_eps: float = 1.0  # cooler effectiveness, relative
    cooler_res: float = 1.0  # cooler air-side flow resistance
    filter_res: float = 1.0
    exhaust_res: float = 1.0
    air_leak: float = 0.0  # share of the charge air lost from the scavenge receiver
    retard: float = 0.0  # degrees of late injection
    atomisation: float = 0.0  # 0-1 loss of spray quality on every cylinder
    power_bias: float = 0.0  # relative error of the shaft power meter
    cylinder: int = 0  # which cylinder is damaged (0 = none)
    leak: float = 0.0  # share of trapped charge lost by that cylinder
    valve: bool = False  # the leak is through the exhaust valve (hot gas goes up the exhaust), not past the rings
    nozzle_wear: float = 0.0  # 0-1 spray loss of that cylinder's injector


@dataclass
class Reading:
    values: dict = field(default_factory=dict)
    cylinders: list = field(default_factory=list)


def _design(load: float) -> dict:
    """Healthy operating targets at this load, from typical two-stroke shop tests."""
    return {"pscav": 1.0 + 2.9 * load**1.1, "eta_i": 0.515 - 0.09 * (load - 0.75) ** 2, "t_exh": 250 + 420 * (load - 0.62) ** 2 + 60 * load, "eps": 0.93 - 0.02 * load}


# How strongly boost answers a relative change in turbocharger efficiency or turbine inlet temperature. The exact power
# balance is close to neutral stability; a fixed moderate gain stands in for the compressor and turbine maps.
MATCHING_GAIN = 1.8


def _turbo(load: float, c: Condition, t_turbine: float, t_air: float) -> float:
    """Compressor pressure ratio from a linearised turbocharger power balance, equal to the design point when healthy."""
    head0 = _design(load)["pscav"] ** K_AIR - 1
    healthy_t = _design(load)["t_exh"] + 273 + 45
    back = 1 + 0.03 * load**2 * (c.exhaust_res - 1)  # turbine outlet pressure, relative
    log_gain = MATCHING_GAIN * (np.log(c.eta_c * c.eta_t) + 0.6 * np.log(t_turbine / healthy_t) - 0.6 * np.log(c.nozzle) - 2.0 * np.log(back)) - 0.004 * (t_air - 298)
    return float((1 + head0 * np.exp(log_gain)) ** (1 / K_AIR))


def _cycle(load: float, c: Condition) -> dict:
    d, t_air, t_water = _design(load), 298.0, 298.0
    t_turbine = d["t_exh"] + 273 + 45
    fuel = load / d["eta_i"]
    for _ in range(6):
        filter_drop = 0.004 * load**2 * (c.filter_res - 1)  # bar of suction lost
        pr = _turbo(load, c, t_turbine, t_air)
        t_comp = t_air * (1 + (pr**K_AIR - 1) / (0.84 * c.eta_c))
        eps = d["eps"] * c.cooler_eps
        t_scav = t_comp - eps * (t_comp - t_water)
        cooler_drop = 140 * load**1.6 * c.cooler_res  # mmH2O
        pscav = max(pr * (1 - filter_drop) - (cooler_drop - 140 * load**1.6) * 9.8e-5, 1.02)
        t_scav0 = t_comp0(load) - d["eps"] * (t_comp0(load) - t_water)
        pscav *= 1 - 0.8 * c.air_leak  # a leaking receiver holds less pressure
        air = (pscav / d["pscav"]) * (t_scav0 / t_scav)  # trapped air, relative
        afr = air / (fuel / (load / d["eta_i"]))
        starve = max(1 / afr - 1, -0.15)
        eta = d["eta_i"] * (1 - 0.09 * starve) * (1 - 0.006 * c.retard) * (1 - 0.035 * c.atomisation)
        fuel = load / eta
        heat = (fuel / (load / d["eta_i"])) / air  # fuel per unit of air
        late = 2.6 * c.retard + 22 * c.atomisation
        t_exh = (t_scav - 273) + (d["t_exh"] - (t_scav0 - 273)) * heat**1.1 + late
        t_turbine = t_exh + 273 + 45
    pcomp = 45.0 * pscav * (d["pscav"] / pscav) ** 0.02
    rise0 = 18 + 24 * np.clip(load, 0.25, 0.85)
    rise = rise0 * (fuel / (load / d["eta_i"])) ** 0.6 * (1 - 0.10 * c.retard) * (1 - 0.22 * c.atomisation)  # coarse spray burns late
    pt = 1 + 0.9 * (pr - 1) / c.nozzle**0.8  # pressure before the turbine
    t_after = (t_turbine) * (1 - 0.78 * c.eta_t * (1 - pt**-K_GAS)) - 273
    mass_flow = air * load**0.75
    return {
        "eta": eta, "eta0": d["eta_i"], "pscav": pscav, "pcomp": pcomp, "pmax": pcomp + rise, "rise": rise, "t_exh": t_exh, "t_before_tc": t_turbine - 273, "t_after_tc": t_after,
        "t_scav": t_scav - 273, "t_water": t_water - 273, "dt_cooler": t_scav - t_water,
        # a fouled compressor needs more speed for the same pressure ratio
        "tc_speed": 16_000 * ((pr**K_AIR - 1) / (4.0**K_AIR - 1)) ** 0.55 * c.nozzle**-0.08 * c.eta_c**-0.7 * (1 + 0.5 * c.air_leak),  # leaking air unloads the compressor
        "dp_cooler": 140 * mass_flow**1.8 / load**1.35 * load**1.6 * c.cooler_res / load**0.0, "dp_filter": 65 * air**1.8 * load**1.3 * c.filter_res,
        "backpressure": 280 * air**1.8 * load**1.5 * c.exhaust_res,
    }


def t_comp0(load: float) -> float:
    return 298.0 * (1 + (_design(load)["pscav"] ** K_AIR - 1) / 0.84)


def sfoc_of(load: float, c: Condition) -> float:
    s = _cycle(load, c)
    base = 3600 / (42.7 * 0.93 * s["eta0"])  # g/kWh: indicated efficiency and 93% mechanical
    return base * s["eta0"] / s["eta"]


def run(load: float, c: Condition, rng: np.random.Generator | None = None, *, channels: set | None = None) -> Reading:
    """What would be read on board; no noise when `rng` is None. `channels` limits what is reported."""
    s = _cycle(load, c)
    noise = (lambda k, table: float(rng.normal(0, table[k]))) if rng is not None else (lambda k, table: 0.0)
    cylinders = []
    for n in range(1, CYLINDERS + 1):
        pcomp, rise, t_exh = s["pcomp"], s["rise"], s["t_exh"]
        if n == c.cylinder:
            pcomp *= 1 - c.leak
            rise *= (1 - 0.7 * c.leak) * (1 - 0.12 * c.nozzle_wear)
            t_exh = s["t_scav"] + (t_exh - s["t_scav"]) / (1 - c.leak) ** 1.5 + 38 * c.nozzle_wear + (260 * c.leak if c.valve else 0.0)
        cylinders.append({"n": n, "pmax": pcomp + rise + noise("pmax", CYL_NOISE), "pcomp": pcomp + noise("pcomp", CYL_NOISE), "t_exh": t_exh + noise("t_exh", CYL_NOISE)})
    sfoc = sfoc_of(load, c)
    if c.cylinder:
        sfoc *= 1 + (0.04 * c.leak + 0.004 * c.nozzle_wear)
    values = {k: s[k] for k in NOISE if k in s}
    values["sfoc"] = sfoc / (1 + c.power_bias)
    for k in ("pmax", "pcomp", "t_exh"):
        values[k] = float(np.mean([x[k] for x in cylinders]))
    values = {k: float(v) + noise(k, NOISE) for k, v in values.items()}
    values |= {"t_water": s["t_water"], "power_kw": MCR_KW * load * (1 + c.power_bias), "rpm": MCR_RPM * load ** (1 / 3)}
    if channels is not None:
        values = {k: v for k, v in values.items() if k in channels or k in ("t_water", "power_kw", "rpm")}
    return Reading(values, cylinders)


def shop_test() -> list[dict]:
    rows = []
    for load in (0.25, 0.4, 0.5, 0.65, 0.75, 0.85, 1.0):
        v = run(load, Condition()).values
        v.pop("t_scav"), v.pop("t_water")
        rows.append({"load": load, **{k: round(float(x), 3) for k, x in v.items()}, "nox": 13.0, "fuel_index": 100 * load})
    return rows


HEALTHY = Condition()


def worse(c: Condition, **changes) -> Condition:
    return replace(c, **changes)
