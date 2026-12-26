"""Brings a measurement to ISO conditions (air 25 °C, water 25 °C, 1000 mbar, fuel of 42,700 kJ/kg).

Without this step a vessel in the tropics would always look faulty. Coefficients: MAN two-stroke manuals and project guides
(sources in docs/SOURCES.md, ISO rows). WinGD does not publish its own: the same ones are used and the result is flagged "approximate".
"""

from __future__ import annotations

T_REF, P_REF, LCV_REF, BACKPRESSURE_REF = 25.0, 1000.0, 42_700.0, 300.0

# A_iso = A + (t − 25)·F·(K + A): pressures here are already absolute, so K = 0
F_AIR = {"pmax": 2.198e-3, "pcomp": 2.954e-3, "pscav": 2.856e-3, "t_exh": -2.466e-3}
F_WATER = {"pmax": -0.810e-3, "pcomp": -1.530e-3, "pscav": -2.220e-3, "t_exh": -0.590e-3}


def sfoc_factor(t_air: float, t_water: float, p_ambient: float) -> float:
    """How much the ambient raises consumption (1.00 = not at all). Values for Pmax not restored to its set point."""
    pct = 0.41 * (t_water - T_REF) / 10 + 0.71 * (t_air - T_REF) / 10 - 0.05 * (p_ambient - P_REF) / 10
    return 1 + pct / 100


def _after_turbine_shift(t_air: float, t_water: float, p_ambient: float) -> float:
    return 1.6 * (t_air - T_REF) - 0.01 * (p_ambient - P_REF) + 0.1 * (t_water - T_REF)


def _ambient(v: dict) -> tuple[float, float, float, float]:
    return (v.get("t_air") or T_REF, v.get("t_water") or T_REF, v.get("p_ambient") or P_REF, v.get("lcv") or LCV_REF)


def to_iso(values: dict) -> dict:
    """Read values → ISO values. What is missing stays missing; local quantities (pressure drops) are not corrected."""
    t_air, t_water, p_amb, lcv = _ambient(values)
    out = {k: v for k, v in values.items() if v is not None}
    for k, f in F_AIR.items():
        if k in out:
            absolute = out[k] + (273.0 if k == "t_exh" else 0.0)
            out[k] += (t_air - T_REF) * f * absolute + (t_water - T_REF) * F_WATER[k] * absolute
    if "t_before_tc" in out:  # same correction as the gases after the valves
        absolute = out["t_before_tc"] + 273.0
        out["t_before_tc"] += (t_air - T_REF) * F_AIR["t_exh"] * absolute + (t_water - T_REF) * F_WATER["t_exh"] * absolute
    if "t_after_tc" in out:
        out["t_after_tc"] -= _after_turbine_shift(t_air, t_water, p_amb)
    if "sfoc" in out:
        out["sfoc"] = out["sfoc"] * lcv / LCV_REF / sfoc_factor(t_air, t_water, p_amb)
    if "tc_speed" in out:
        out["tc_speed"] *= (298.0 / (273.0 + t_air)) ** 0.5
    return out


def from_iso(iso: dict, ambient: dict) -> dict:
    """The inverse, for the simulated engine: what the instruments would read in that ambient."""
    t_air, t_water, p_amb, lcv = _ambient(ambient)
    read = dict(iso)
    for k, f in {**F_AIR, "t_before_tc": F_AIR["t_exh"]}.items():
        if k in read:
            z = 273.0 if k.startswith("t_") else 0.0
            fw = F_WATER["t_exh" if k.startswith("t_") else k]
            read[k] = (read[k] + z) / (1 + (t_air - T_REF) * f + (t_water - T_REF) * fw) - z
    if "t_after_tc" in read:
        read["t_after_tc"] += _after_turbine_shift(t_air, t_water, p_amb)
    if "sfoc" in read:
        read["sfoc"] = read["sfoc"] * LCV_REF / lcv * sfoc_factor(t_air, t_water, p_amb)
    if "tc_speed" in read:
        read["tc_speed"] /= (298.0 / (273.0 + t_air)) ** 0.5
    return {**read, **{k: ambient[k] for k in ("t_air", "t_water", "p_ambient", "lcv") if ambient.get(k) is not None}}
