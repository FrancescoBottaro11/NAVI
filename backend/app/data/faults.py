"""Fault cards: how a fault is recognised, what it means for a non-engineer, how to fix it.

`signature` says how much each quantity moves with an average fault at 75% load. Signs come from the manuals; magnitudes are partly
derived from published sensitivities and partly DESIGN ESTIMATES (docs/SOURCES.md): they must be tuned with real data.
`frequency` weighs the prior probability: more than half of real problems are in injection, about 12% in the instruments.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Card:
    code: str
    name: str
    plain: str  # what happens, without technical words
    why_fuel: str
    check: str  # how to be sure before acting
    remedy: str
    location: str  # constants.LOCATIONS
    duration: str
    urgency: str
    signature: dict[str, float] = field(default_factory=dict)
    cylinder_signature: dict[str, float] | None = None  # single-cylinder faults only: {pmax, pcomp, t_exh}
    frequency: float = 0.05
    adjustable: bool = False  # fixed by changing a setting, without dismantling anything
    family: str = "engine"  # air | exhaust | injection | cylinder | measurement | hull


_C = [
    Card("air_filter", "Dirty air filter", "The engine is breathing with difficulty: the filter in front of the turbocharger is clogged.",
         "With less air the fuel burns worse and the exhaust gets hotter.", "Look at the filters and the pressure drop: more than 50% above the shop test means they need cleaning.",
         "Wash or replace the filter pads.", "at_sea", "1-2 hours", "within a week",
         {"sfoc": 0.5, "pmax": -1, "pcomp": -1.5, "pscav": -0.03, "t_exh": 6, "t_before_tc": 6, "t_after_tc": 5, "tc_speed": 0.5, "dp_filter": 60, "fuel_index": 0.3}, frequency=0.06, family="air"),
    Card("fouled_compressor", "Fouled turbocharger compressor", "The part of the turbocharger that pushes the air is coated with dirt and pushes less.",
         "Less air reaches the engine: pressure drops and combustion gets worse.", "Compare speed and air pressure before and after a wash.",
         "Water-wash the compressor with the engine warm at high load. If that is not enough, open the turbocharger in port.", "at_sea", "half an hour", "within a week",
         {"sfoc": 1.3, "pmax": -4, "pcomp": -5, "pscav": -0.12, "t_exh": 12, "t_before_tc": 13, "t_after_tc": 13, "tc_speed": 1.2, "dt_cooler": 1, "backpressure": -6, "fuel_index": 1}, frequency=0.05, family="air"),
    Card("fouled_turbine", "Fouled or worn turbocharger turbine", "The part of the turbocharger driven by the exhaust gas works less well, so it pushes less air into the engine.",
         "The engine gets less air and throws more heat up the funnel.", "Look at turbocharger speed: lower than normal with hotter gas points at the turbine.",
         "Wash the turbine at reduced load. If it does not recover, check the nozzle ring in port.", "at_sea", "1-2 hours", "within a week",
         {"sfoc": 2, "pmax": -5, "pcomp": -6, "pscav": -0.15, "t_exh": 18, "t_before_tc": 20, "t_after_tc": 20, "tc_speed": -3, "dp_cooler": -7, "backpressure": -7, "fuel_index": 1}, frequency=0.07, family="air"),
    Card("fouled_air_cooler", "Fouled air cooler (air side)", "The radiator that cools the engine's air is clogged: air gets through with difficulty and stays hot.",
         "Hotter air means less oxygen: the engine burns more fuel for the same power.", "Pressure drop across the cooler: more than 50% above the shop test means it must be cleaned.",
         "Chemically clean the air side of the cooler.", "in_port", "4-6 hours with the engine stopped", "at the next port call",
         {"sfoc": 0.8, "pmax": -1, "pcomp": -1, "pscav": -0.02, "t_exh": 7, "t_before_tc": 8, "t_after_tc": 6, "tc_speed": 0.7, "dp_cooler": 80, "dt_cooler": 5, "fuel_index": 0.5}, frequency=0.08, family="air"),
    Card("low_cooling_water", "Too little water to the air cooler", "Not enough water is passing to cool the engine's air, or the tubes are scaled.",
         "Air enters hot: every extra 10 °C costs about 1 g/kWh.", "Normal air pressure drop but hot air: check valves, water strainers and pump.",
         "Check valves, strainers and water pump. If that is not enough, clean the tubes in port.", "at_sea", "1-3 hours", "within a week",
         {"sfoc": 1, "pmax": 1, "pcomp": 2, "pscav": 0.06, "t_exh": 5, "t_before_tc": 5, "t_after_tc": 1, "tc_speed": 1, "dt_cooler": 10, "fuel_index": 0.5}, frequency=0.05, family="air"),
    Card("high_backpressure", "Obstructed exhaust", "The gases struggle to get out: exhaust boiler, scrubber or exhaust pipes are fouled with soot.",
         "The turbocharger works against a plug, pushes less air and the engine burns more.", "Measure the pressure drop across boiler and scrubber separately. MAN limit: 350 mmH₂O at full power.",
         "Soot-blow every day. Wash the exhaust boiler at the next call.", "at_sea", "1 hour", "within a few days: soot can catch fire",
         {"sfoc": 1, "pmax": -1.7, "pcomp": -1.9, "pscav": -0.04, "t_exh": 10, "t_before_tc": 12, "t_after_tc": 10, "tc_speed": -1, "backpressure": 130, "fuel_index": 0.5}, frequency=0.05, family="exhaust"),
    Card("retarded_injection", "Late combustion on all cylinders", "The fuel is injected a bit too late, so the push on the piston is weaker than it should be.",
         "Every bar of peak pressure missing costs 0.20-0.25 g/kWh.", "Normal compression but low peak pressure on all cylinders.",
         "Correct the Pmax setting, staying within the engine limits and the NOx technical file.", "at_sea", "a few minutes", "as soon as the sea is calm",
         {"sfoc": 2.2, "pmax": -9, "t_exh": 8, "t_before_tc": 8, "t_after_tc": 5, "tc_speed": 0.7, "fuel_index": 1}, frequency=0.16, adjustable=True, family="injection"),
    Card("worn_injectors", "Worn injectors on all cylinders", "The fuel nozzles are worn: the spray is coarse and burns badly.",
         "The fuel burns late and incompletely.", "Hot gas on all cylinders and slightly low peak pressure. Check the hours since the last overhaul.",
         "Replace the injectors with overhauled ones.", "in_port", "1-2 hours per cylinder", "at the next port call",
         {"sfoc": 2, "pmax": -4, "pscav": 0.03, "t_exh": 17, "t_before_tc": 17, "t_after_tc": 11, "tc_speed": 1, "fuel_index": 1}, frequency=0.09, family="injection"),
    Card("wrong_lcv", "Wrong fuel data", "The engine seems to burn more, but it may be the fuel that holds less energy than stated.",
         "It is not real waste: more grams are needed because each gram gives less.", "Take the calorific value from the bunker certificate and redo the sum.",
         "Enter the correct calorific value.", "at_sea", "a few minutes", "before any other action",
         {"sfoc": 4, "fuel_index": 2.4}, frequency=0.05, family="measurement"),
    Card("power_sensor_fault", "Wrong power reading", "The engine is fine: it is the instrument measuring power that gives a wrong number.",
         "The calculated consumption looks high, but temperatures, pressures and turbocharger are normal.", "Zero the shaft torque meter and take the reading again.",
         "Zero and calibrate the torque meter. Do not work on the engine until the figure is reliable.", "at_sea", "1-2 hours", "now: every other number depends on it",
         {"sfoc": 6}, frequency=0.07, family="measurement"),
    # Single-cylinder faults
    Card("worn_injector", "Worn injector", "This cylinder's fuel nozzle is worn: it burns badly and the gas comes out too hot.",
         "That cylinder does less work with the same fuel and the others must make up for it.", "Hot gas and low peak pressure on this cylinder only, with normal compression.",
         "Replace the cylinder's injector with an overhauled one.", "in_port", "1-2 hours", "at the next port call",
         {"sfoc": 0.4}, {"pmax": -5, "pcomp": 0, "t_exh": 30}, frequency=0.10, family="injection"),
    Card("blocked_injector", "Partly blocked injector", "Less fuel reaches this cylinder: it works less than the others, which must make up for it.",
         "The engine is unbalanced and the other cylinders work away from their best point.", "Gas colder than the others and low peak pressure on this cylinder only.",
         "Replace the cylinder's injector and check the pump.", "in_port", "1-2 hours", "at the next port call",
         {"sfoc": 0.4}, {"pmax": -6, "pcomp": 0, "t_exh": -35}, frequency=0.05, family="injection"),
    Card("leaking_exhaust_valve", "Leaking exhaust valve", "This cylinder's valve does not close properly: part of the push escapes up the funnel.",
         "Pressure is lost before it can push the piston.", "Low compression and very hot gas on the same cylinder; at low load you can hear it blowing.",
         "Replace the valve with the spare.", "in_port", "3-6 hours", "soon: the burning gets worse quickly",
         {"sfoc": 0.8}, {"pmax": -8, "pcomp": -5, "t_exh": 40}, frequency=0.04, family="cylinder"),
    Card("worn_piston_rings", "Worn piston rings", "The rings sealing this cylinder's piston are worn: pressure leaks downwards.",
         "Compression is lost, so the fuel gives less.", "Low compression and peak pressure, gas only slightly hotter. Confirm by inspecting through the scavenge ports.",
         "Inspect through the ports and, if confirmed, replace the rings.", "in_port", "10-18 hours", "plan it for the next long port stay",
         {"sfoc": 0.6}, {"pmax": -6, "pcomp": -6, "t_exh": 14}, frequency=0.04, family="cylinder"),
    Card("unbalanced_cylinder", "Unbalanced cylinder", "This cylinder pushes less than the others but does not look faulty: it is its setting.",
         "Cylinders should be within 3 bar of each other.", "Peak pressure out by more than 3 bar, with normal compression and temperature.",
         "Rebalance that cylinder's setting.", "at_sea", "a few minutes", "as soon as the sea is calm",
         {"sfoc": 0.2}, {"pmax": -6, "pcomp": 0, "t_exh": 4}, frequency=0.05, adjustable=True, family="injection"),
    Card("temp_sensor_fault", "Faulty cylinder thermometer", "This cylinder's pressures are normal: it is probably the thermometer that is wrong.",
         "It is not waste: it is a figure to ignore.", "Swap the thermometer with a neighbouring cylinder's and see whether the error follows it.",
         "Replace the thermometer.", "at_sea", "under an hour", "with routine maintenance",
         {}, {"pmax": 0, "pcomp": 0, "t_exh": -60}, frequency=0.03, family="measurement"),
    # The open world: what the cards above do not explain
    Card("unknown_anomaly", "Unclassified engine anomaly", "Several readings are out of line in a way that matches none of the faults NAVI knows.",
         "Something changed, but the data do not say what.", "Check the sensors behind the out-of-range readings first, then inspect the systems they belong to.",
         "Do not replace parts on this evidence: verify the readings and repeat the measurement.", "at_sea", "to be established", "check at the next opportunity",
         {}, frequency=0.0, family="engine"),
    # Outside the engine
    Card("fouled_hull", "Fouled hull", "Weed and growth on the hull hold the vessel back: the engine is fine but has to push harder.",
         "More power is needed for the same speed, so more fuel every day.", "Speed falling at the same power, day after day. Confirm with a diver inspection.",
         "Clean the hull and polish the propeller.", "in_port", "1-3 days", "at the next port where it can be done",
         {}, frequency=0.0, family="hull"),
]
CARDS: dict[str, Card] = {c.code: c for c in _C}
ENGINE_FAULTS = [c for c in _C if c.cylinder_signature is None and c.frequency > 0]
CYLINDER_FAULTS = [c for c in _C if c.cylinder_signature is not None]
