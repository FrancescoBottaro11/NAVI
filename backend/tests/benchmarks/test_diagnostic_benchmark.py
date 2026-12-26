"""Diagnosis measured against a model that does not share its assumptions (see independent_engine.py).

This is misspecified simulation validation, NOT real-vessel validation.
"""

from collections import Counter

import numpy as np
import pytest

from app import models
from app.services import analysis
from tests.benchmarks import independent_engine as E

FAULTS = {
    "air_filter": lambda r: {"filter_res": r.uniform(1.9, 2.8)},
    "fouled_compressor": lambda r: {"eta_c": r.uniform(0.90, 0.945)},
    "fouled_turbine": lambda r: {"eta_t": r.uniform(0.89, 0.935), "nozzle": r.uniform(0.95, 0.99)},
    "fouled_air_cooler": lambda r: {"cooler_res": r.uniform(1.6, 2.2), "cooler_eps": r.uniform(0.94, 0.97)},
    "low_cooling_water": lambda r: {"cooler_eps": r.uniform(0.88, 0.93)},
    "high_backpressure": lambda r: {"exhaust_res": r.uniform(1.4, 1.9)},
    "retarded_injection": lambda r: {"retard": r.uniform(1.4, 2.6)},
    "worn_injectors": lambda r: {"atomisation": r.uniform(0.6, 1.0)},
    "power_sensor_fault": lambda r: {"power_bias": r.choice([-1, 1]) * r.uniform(0.035, 0.05)},
}
CYLINDER = {
    "worn_injector": lambda r: {"nozzle_wear": r.uniform(0.7, 1.0)},
    "leaking_exhaust_valve": lambda r: {"leak": r.uniform(0.05, 0.08), "valve": True},
}
PAIRS = [("fouled_air_cooler", "retarded_injection"), ("air_filter", "worn_injectors"), ("fouled_turbine", "high_backpressure"), ("high_backpressure", "retarded_injection")]
# A noon-sheet subset: scavenge air temperature instead of the cooler difference, no filter drop and no back pressure
NOON = {"sfoc", "pmax", "pcomp", "pscav", "t_exh", "t_before_tc", "tc_speed", "dp_cooler", "t_scav"}
CASES_PER_FAULT = 12


@pytest.fixture(scope="module")
def engine():
    return models.Engine(maker="MAN B&W", model="6S60ME", control="electronic", cylinders=E.CYLINDERS, mcr_kw=E.MCR_KW, mcr_rpm=E.MCR_RPM, shop_test=E.shop_test(), limits={}, adjustments={})


def diagnose(engine, condition, load, rng, channels=None):
    reading = E.run(load, condition, rng, channels=channels)
    result, found = analysis.analyse(engine, reading.values, reading.cylinders, load, {})
    return found


def cases(rng, names):
    changes = {}
    for name in names:
        changes |= (FAULTS | CYLINDER)[name](rng)
    if any(n in CYLINDER for n in names):
        changes["cylinder"] = int(rng.integers(1, E.CYLINDERS + 1))
    return E.worse(E.HEALTHY, **changes), float(rng.uniform(0.6, 0.85))


def run_benchmark(engine) -> dict:
    rng = np.random.default_rng(20261226)
    recall, confusion, scored = {}, Counter(), []  # scored: (confidence, correct)

    def evaluate(names, channels=None):
        condition, load = cases(rng, names)
        found = diagnose(engine, condition, load, rng, channels)
        scored.extend((f.confidence, f.fault in names) for f in found if f.fault != "unknown_anomaly")
        for name in names:
            if name not in [f.fault for f in found]:
                confusion[(name, ", ".join(sorted(f.fault for f in found)) or "nothing")] += 1
        return found

    for name in [*FAULTS, *CYLINDER]:
        recall[name] = sum(name in [f.fault for f in evaluate([name])] for _ in range(CASES_PER_FAULT)) / CASES_PER_FAULT
    single = float(np.mean(list(recall.values())))
    pairs = [sum(n in [f.fault for f in found] for n in pair) / 2 for pair in PAIRS for found in [evaluate(list(pair)) for _ in range(8)]]
    noon = [name in [f.fault for f in evaluate([name], NOON)] for name in ("fouled_compressor", "fouled_air_cooler", "low_cooling_water", "retarded_injection") for _ in range(8)]
    healthy = [bool(diagnose(engine, E.HEALTHY, float(rng.uniform(0.55, 0.85)), rng)) for _ in range(60)]
    # Faults NAVI has no card for
    unmodelled = [
        {"atomisation": 0.5, "retard": -1.5},  # fuel heater failure: poor spray and early ignition
        {"eta_c": 1.07, "exhaust_res": 2.0},  # exhaust bypass stuck open
        {"air_leak": 0.07},  # scavenge receiver leaking charge air
        {"filter_res": 0.2, "eta_c": 0.93, "cooler_eps": 1.04},  # filter element missing, compressor eroded
    ]
    overconfident = []
    for changes in unmodelled:
        for _ in range(10):
            found = diagnose(engine, E.worse(E.HEALTHY, **changes), float(rng.uniform(0.6, 0.85)), rng)
            overconfident.append(any(f.fault != "unknown_anomaly" and f.confidence >= 0.8 for f in found))
    conf, right = np.array([c for c, _ in scored]), np.array([ok for _, ok in scored])
    ece = 0.0
    for lo in (0.5, 0.6, 0.7, 0.8, 0.9):
        m = (conf >= lo) & (conf < lo + 0.1 if lo < 0.9 else conf <= 1)
        if m.any():
            ece += m.mean() * abs(right[m].mean() - conf[m].mean())
    return {
        "recall": recall, "single": single, "pairs": float(np.mean(pairs)), "noon": float(np.mean(noon)), "false_alarms": float(np.mean(healthy)), "wrong_on_unmodelled": float(np.mean(overconfident)),
        "ece": float(ece), "brier": float(np.mean((conf - right) ** 2)), "confusion": confusion,
        "cases": CASES_PER_FAULT * len(recall) + len(pairs) + len(noon) + len(healthy) + len(overconfident),
    }


def test_benchmark(engine):
    r = run_benchmark(engine)
    lines = [f"Simulation benchmark, {r['cases']} cases (not a validation on real vessels)"]
    lines += [f"  recall {k:24s} {v:.0%}" for k, v in r["recall"].items()]
    lines += [f"  single-fault recall {r['single']:.0%} · two faults {r['pairs']:.0%} · noon-sheet channels {r['noon']:.0%}",
              f"  false alarms {r['false_alarms']:.1%} · confident wrong fault on unmodelled {r['wrong_on_unmodelled']:.0%} · ECE {r['ece']:.3f} · Brier {r['brier']:.3f}"]
    lines += [f"  missed {name} -> {seen}: {n}" for (name, seen), n in r["confusion"].most_common(8)]
    print("\n" + "\n".join(lines))
    assert r["cases"] >= 150
    assert r["single"] >= 0.80
    assert r["pairs"] >= 0.70
    assert r["false_alarms"] <= 0.05
    assert r["wrong_on_unmodelled"] <= 0.10
    assert r["ece"] <= 0.15
