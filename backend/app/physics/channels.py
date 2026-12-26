"""Quantities read on the engine: the name people see, unit, decimals and how wrong a normal reading can be.

`sigma` is one standard deviation covering instrument error, ISO correction and the spread between identical engines. It is a
design estimate: below 2 sigma a deviation means nothing.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Quantity:
    key: str
    name: str
    unit: str
    decimals: int
    sigma: float
    explanation: str
    relative: bool = False  # the deviation is in percent


_LIST = [
    Quantity("sfoc", "Specific fuel consumption (SFOC)", "g/kWh", 1, 1.0, "Grams of fuel for every kilowatt-hour: the lower, the better."),
    Quantity("pmax", "Peak firing pressure (Pmax)", "bar", 1, 1.3, "The pressure peak when the fuel burns. If it is low, energy is wasted."),
    Quantity("pcomp", "Compression pressure (Pcomp)", "bar", 1, 1.3, "The pressure of the air squeezed by the piston, before the fuel burns."),
    Quantity("pscav", "Scavenge air pressure (Pscav)", "bar", 2, 0.035, "The air the turbocharger pushes into the engine."),
    Quantity("t_exh", "Exhaust temp. after valves", "°C", 0, 5.0, "How hot the gases leaving the cylinders are."),
    Quantity("t_before_tc", "Exhaust temp. before turbine", "°C", 0, 5.5, "How hot the gases entering the turbocharger are."),
    Quantity("t_after_tc", "Exhaust temp. after turbine", "°C", 0, 4.5, "How much heat is left in the gases after the turbocharger."),
    Quantity("tc_speed", "Turbocharger speed", "%", 1, 0.7, "How fast the turbocharger spins compared with the engine when new.", True),
    Quantity("dp_cooler", "Air cooler pressure drop", "mmH₂O", 0, 13.0, "How hard it is for air to pass through the cooler. If it rises, the cooler is dirty."),
    Quantity("dp_filter", "Air filter pressure drop", "mmH₂O", 0, 10.0, "How hard it is for air to pass through the filter. If it rises, the filter is dirty."),
    Quantity("dt_cooler", "Cooled air to water difference", "°C", 1, 1.2, "If it grows, the cooler no longer takes enough heat out of the air."),
    Quantity("backpressure", "Exhaust back pressure", "mmH₂O", 0, 16.0, "How much resistance the gases meet on their way out of the funnel."),
    Quantity("fuel_index", "Fuel pump index", "%", 1, 0.9, "How much fuel the pumps deliver for the same power.", True),
]
QUANTITIES: dict[str, Quantity] = {q.key: q for q in _LIST}
CHANNELS = tuple(QUANTITIES)

# Values read on board that the analysis needs but does not compare with the shop test by themselves
AMBIENT = {
    "t_air": ("Intake air", "°C"),
    "t_water": ("Cooling water to the air cooler", "°C"),
    "p_ambient": ("Ambient air pressure", "mbar"),
    "lcv": ("Fuel lower calorific value", "kJ/kg"),
}
