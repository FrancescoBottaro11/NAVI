"""The digital twin: what changes in the engine when a setting is touched.

A simple, declared model, not a full thermodynamic simulation. The slope of Pmax (0.20-0.25 g/kWh per bar) is published by MAN;
NOx per bar, the exhaust valve effect and temperatures are ESTIMATES (docs/SOURCES.md). That is why the twin is only the
optimiser's starting point, which then learns from the real engine.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.physics.curves import ShopCurve
from app.physics.optimizer import Constraint, Variable

COEFFICIENTS = {
    "sfoc_pmax": -0.23, "sfoc_pmax2": 0.006,  # g/kWh per bar, and how much the effect fades
    "sfoc_pcomp": -0.05, "sfoc_pcomp2": 0.009,
    "sfoc_exh_open2": 0.45, "exh_open_optimum": 0.9,  # degrees of earlier opening that pay off at low load
    "nox_pmax": 0.20, "nox_pcomp": 0.04, "nox_exh_open": -0.15,
    "t_pmax": -1.0, "t_pcomp": -0.4, "t_exh_open": 4.0,
    "tc_pmax": -0.05, "tc_exh_open": 0.7,
}


@dataclass(frozen=True)
class Lever:
    key: str
    name: str
    unit: str
    min: float
    max: float
    step: float
    explanation: str
    location: str  # where it is on the panel


MAN = [
    Lever("pmax", "Peak firing pressure (Pmax)", "bar", -6, 12, 0.5, "The higher it is, the more energy comes out of the same fuel, as long as the engine can take it.", "MOP panel → Process Adjustment → Cylinder Press. → Pmax offset"),
    Lever("compression_ratio", "Compression ratio", "", -0.6, 1.0, 0.1, "How much the air is squeezed before burning: it makes room for a higher Pmax.", "MOP panel → Process Adjustment → Pcomp/Pscav ratio offset"),
    Lever("exhaust_open", "Exhaust valve opening", "°", -2.0, 0.0, 0.5, "Opening earlier gives the turbocharger more push but takes some work away from the piston.", "MOP panel → Exhaust Valve → Open timing offset"),
]
WINGD = [
    Lever("injection_timing", "Injection timing advance", "°", -1.5, 1.5, 0.1, "Injecting earlier raises Pmax and gets more out of the fuel.", "flexView → Adjust → Injection begin offset"),
    Lever("exhaust_close", "Exhaust valve closing", "°", -1.5, 2.0, 0.25, "Closing earlier traps more air and raises compression.", "flexView → Adjust → Exhaust valve closing offset"),
]
CAMSHAFT = [
    Lever("vit", "Peak firing pressure (via VIT)", "bar", -5, 6, 1.0, "The common VIT pin is moved, advancing injection on all cylinders.", "VIT common pin, about 1 bar per shim"),
]


def levers(maker: str, control: str) -> list[Lever]:
    if control == "camshaft":
        return CAMSHAFT
    return WINGD if maker.lower().startswith(("wingd", "wärtsilä", "wartsila")) else MAN


def _physical(x: np.ndarray, group: list[Lever], pscav: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Settings → changes in (Pmax, compression, degrees of earlier exhaust opening)."""
    zero = np.zeros(len(x))
    if group is CAMSHAFT:
        return x[:, 0], zero, zero
    if group is WINGD:
        dc = 2.5 * x[:, 1]
        return 3.2 * x[:, 0] + 0.8 * dc, dc, zero
    return x[:, 0], x[:, 1] * pscav, -x[:, 2]


def effects(x: np.ndarray, group: list[Lever], load: float, pscav: float, coeff: dict | None = None, drift: float = 0.0) -> dict[str, np.ndarray]:
    """Changes from the engine with all settings at zero. `drift` = bar of Pmax lost compared with the shop test."""
    c = {**COEFFICIENTS, **(coeff or {})}
    x = np.atleast_2d(np.asarray(x, dtype=float))
    dp, dc, de = _physical(x, group, pscav)
    q = lambda p: c["sfoc_pmax"] * p + c["sfoc_pmax2"] * p**2
    optimum = c["exh_open_optimum"] * float(np.clip((0.85 - load) / 0.35, 0, 1))
    return {
        "sfoc": q(dp + drift) - q(drift) + c["sfoc_pcomp"] * dc + c["sfoc_pcomp2"] * dc**2 + c["sfoc_exh_open2"] * ((de - optimum) ** 2 - optimum**2) * 0.5,
        "pmax": dp, "pcomp": dc,
        "nox": c["nox_pmax"] * dp + c["nox_pcomp"] * dc + c["nox_exh_open"] * de,
        "t_exh": c["t_pmax"] * dp + c["t_pcomp"] * dc + c["t_exh_open"] * de,
        "t_before_tc": c["t_pmax"] * dp + c["t_pcomp"] * dc + c["t_exh_open"] * de,
        "t_after_tc": 0.7 * c["t_pmax"] * dp + 0.3 * c["t_exh_open"] * de,
        "tc_speed": c["tc_pmax"] * dp + c["tc_exh_open"] * de,
        "pscav": 0.012 * de - 0.002 * dp,
    }


CONSTRAINT_NAMES = {
    "pmax_high": ("Pmax at 90% load", "bar"),
    "pressure_rise": ("Rise from compression to peak pressure", "bar"),
    "t_before_tc": ("Exhaust temp. before turbine", "°C"),
    "tc_speed": ("Turbocharger speed", "%"),
    "nox": ("Nitrogen oxides (NOx)", "g/kWh"),
}


class Problem:
    """The optimiser's problem for one engine at one load: variables, constraints and the physics that predicts them."""

    def __init__(self, *, maker: str, control: str, curve: ShopCurve, limits: dict, load: float, state: dict[str, float]) -> None:
        """`state` = the ISO values expected now with all settings at zero."""
        self.group = levers(maker, control)
        self.curve, self.limits, self.load, self.state = curve, limits, load, state
        self.rise90 = (curve.at("pmax", 0.9) or 0) - (curve.at("pmax", load) or 0) if load < 0.9 else 0.0
        self.tc_at_90 = 100.0 * ((curve.at("tc_speed", 0.9) or 1) / (limits.get("tc_speed") or 1e9)) if limits.get("tc_speed") else 0
        self.drift = min((state.get("pmax") or 0) - (curve.at("pmax", load) or 0), 0.0)
        self.variables = [Variable(v.key, v.min, v.max, v.step) for v in self.group]
        noise = {"pmax_high": 0.5, "pressure_rise": 0.6, "t_before_tc": 2.0, "tc_speed": 0.2, "nox": 0.12}
        scale = {"pmax_high": 1.2, "pressure_rise": 1.5, "t_before_tc": 5.0, "tc_speed": 0.5, "nox": 0.35}
        lim = {"pmax_high": limits.get("pmax"), "pressure_rise": limits.get("pressure_rise"), "t_before_tc": limits.get("t_before_tc"), "tc_speed": 97.0 if limits.get("tc_speed") else None, "nox": limits.get("nox")}
        self.constraints = [Constraint(k, float(v), noise[k], scale[k]) for k, v in lim.items() if v is not None]

    def from_effects(self, e: dict[str, np.ndarray]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        s = self.state
        c = {
            "pmax_high": s["pmax"] + self.rise90 + e["pmax"],
            "pressure_rise": s["pmax"] - s["pcomp"] + e["pmax"] - e["pcomp"],
            "t_before_tc": s["t_before_tc"] + e["t_before_tc"],
            "tc_speed": self.tc_at_90 + e["tc_speed"],
            "nox": s["nox"] + e["nox"],
        }
        return s["sfoc"] + e["sfoc"], {v.key: c[v.key] for v in self.constraints}

    def physics(self, x: np.ndarray) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        return self.from_effects(effects(x, self.group, self.load, self.state["pscav"], drift=self.drift))

    def vector(self, adjustments: dict) -> np.ndarray:
        return np.array([float(adjustments.get(v.key, 0.0)) for v in self.group])

    def as_dict(self, x: np.ndarray) -> dict[str, float]:
        return {v.key: round(float(a), 2) + 0.0 for v, a in zip(self.group, x)}
