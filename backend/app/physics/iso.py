"""Brings a measurement to ISO conditions (air 25 °C, cooling water 25 °C, 1000 mbar, fuel of 42,700 kJ/kg).

Without this step a vessel in the tropics would always look faulty. Coefficients: MAN two-stroke manuals and project guides
(sources in docs/SOURCES.md, ISO rows). WinGD does not publish its own: the same ones are used and the result is flagged "approximate".

Two consumption corrections exist: with Pmax restored to its set point by the engine control ("adjusted") and without
("unadjusted"). Pressures also scale with the barometric pressure, a first-order approximation: more ambient pressure, more
trapped air.
"""

from __future__ import annotations

T_REF, P_REF, LCV_REF, BACKPRESSURE_REF = 25.0, 1000.0, 42_700.0, 300.0

# A_iso = A + (t − 25)·F·(K + A): pressures here are already absolute, so K = 0
F_AIR = {"pmax": 2.198e-3, "pcomp": 2.954e-3, "pscav": 2.856e-3, "t_exh": -2.466e-3}
F_WATER = {"pmax": -0.810e-3, "pcomp": -1.530e-3, "pscav": -2.220e-3, "t_exh": -0.590e-3}
PRESSURES = ("pmax", "pcomp", "pscav")

# % of consumption per +10 °C of air and of cooling water; the barometric term is the same in both modes
SFOC_AIR_WATER = {"unadjusted": (0.71, 0.41), "adjusted": (0.20, 0.60)}
SFOC_BARO = -0.05  # % per +10 mbar
# Installed back pressure above the reference (scrubber, SCR): g/kWh per 300 mmH2O
BACKPRESSURE_SFOC = 0.5


def uses_adjusted_pmax(engine) -> bool:
    """Electronic engines keep Pmax at its set point; camshaft engines do not. Each engine can override it."""
    mode = (getattr(engine, "limits", None) or {}).get("iso_pmax_mode")
    return mode == "adjusted" if mode in SFOC_AIR_WATER else getattr(engine, "control", "") == "electronic"


def structural_backpressure(engine) -> float:
    """mmH2O above the reference that come with the installation, not with fouling. 0 when none is declared."""
    declared = float((getattr(engine, "limits", None) or {}).get("baseline_backpressure_mmh2o") or 0)
    return max(declared - BACKPRESSURE_REF, 0.0)


def sfoc_factor(t_air: float, t_water: float, p_ambient: float, adjusted: bool = False) -> float:
    """How much the ambient raises consumption (1.00 = not at all)."""
    air, water = SFOC_AIR_WATER["adjusted" if adjusted else "unadjusted"]
    pct = air * (t_air - T_REF) / 10 + water * (t_water - T_REF) / 10 + SFOC_BARO * (p_ambient - P_REF) / 10
    return 1 + pct / 100


def _after_turbine_shift(t_air: float, t_water: float, p_ambient: float) -> float:
    return 1.6 * (t_air - T_REF) - 0.01 * (p_ambient - P_REF) + 0.1 * (t_water - T_REF)


def _ambient(v: dict) -> tuple[float, float, float, float]:
    given = lambda k, default: default if v.get(k) is None else v[k]
    return (given("t_air", T_REF), given("t_water", T_REF), v.get("p_ambient") or P_REF, v.get("lcv") or LCV_REF)


def _factor(key: str, t_air: float, t_water: float) -> float:
    k = "t_exh" if key.startswith("t_") else key
    return 1 + (t_air - T_REF) * F_AIR[k] + (t_water - T_REF) * F_WATER[k]


def to_iso(values: dict, *, adjusted: bool = False, backpressure_offset: float = 0.0) -> dict:
    """Read values → ISO values. What is missing stays missing; local quantities (pressure drops) are not corrected."""
    t_air, t_water, p_amb, lcv = _ambient(values)
    out = {k: v for k, v in values.items() if v is not None}
    for k in (*PRESSURES, "t_exh", "t_before_tc"):
        if k in out:
            z = 273.0 if k.startswith("t_") else 0.0
            out[k] = (out[k] + z) * _factor(k, t_air, t_water) * (P_REF / p_amb if k in PRESSURES else 1.0) - z
    if "t_after_tc" in out:
        out["t_after_tc"] -= _after_turbine_shift(t_air, t_water, p_amb)
    if "sfoc" in out:
        out["sfoc"] = out["sfoc"] * lcv / LCV_REF / sfoc_factor(t_air, t_water, p_amb, adjusted) - BACKPRESSURE_SFOC * backpressure_offset / BACKPRESSURE_REF
    if "backpressure" in out:  # only the declared installation: fouling stays visible to the diagnosis
        out["backpressure"] -= backpressure_offset
    if "tc_speed" in out:
        out["tc_speed"] *= (298.0 / (273.0 + t_air)) ** 0.5
    return out


def from_iso(iso: dict, ambient: dict, *, adjusted: bool = False, backpressure_offset: float = 0.0) -> dict:
    """The exact inverse, for the simulated engine: what the instruments would read in that ambient."""
    t_air, t_water, p_amb, lcv = _ambient(ambient)
    read = dict(iso)
    for k in (*PRESSURES, "t_exh", "t_before_tc"):
        if k in read:
            z = 273.0 if k.startswith("t_") else 0.0
            read[k] = (read[k] + z) / (_factor(k, t_air, t_water) * (P_REF / p_amb if k in PRESSURES else 1.0)) - z
    if "t_after_tc" in read:
        read["t_after_tc"] += _after_turbine_shift(t_air, t_water, p_amb)
    if "sfoc" in read:
        read["sfoc"] = (read["sfoc"] + BACKPRESSURE_SFOC * backpressure_offset / BACKPRESSURE_REF) * LCV_REF / lcv * sfoc_factor(t_air, t_water, p_amb, adjusted)
    if "backpressure" in read:
        read["backpressure"] += backpressure_offset
    if "tc_speed" in read:
        read["tc_speed"] /= (298.0 / (273.0 + t_air)) ** 0.5
    return {**read, **{k: ambient[k] for k in ("t_air", "t_water", "p_ambient", "lcv") if ambient.get(k) is not None}}


DERIVED_DT = "Derived air cooler ΔT from scavenge air and cooling water temperatures."
BAD_SCAV = "Scavenge air temperature is at or below cooling water temperature; check sensors."


def derive_dt_cooler(values: dict) -> tuple[dict, str | None]:
    """Performance sheets give the two temperatures, not their difference. Returns (values, note or warning)."""
    scav, water = values.get("t_scav"), values.get("t_water")
    if values.get("dt_cooler") is not None or scav is None or water is None:
        return values, None
    if scav <= water:
        return values, BAD_SCAV
    if scav - water > 45:
        return values, "Scavenge air temperature is more than 45 °C above the cooling water; check sensors."
    return {**values, "dt_cooler": round(scav - water, 2)}, DERIVED_DT
