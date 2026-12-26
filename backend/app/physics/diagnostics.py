"""Diagnosis: the deviations are read all together and we look for the set of causes that explains them best.

Every combination of at most three faults is a hypothesis. The expected deviation is the sum of the signatures, each multiplied
by its intensity (unknown, a priori around 1). For each hypothesis the probability of the data is computed in closed form (all
Gaussian) and the confidence in a fault is the sum of the probabilities of the hypotheses containing it. So a fault with two
signals (hot gases) is not mistaken for three, and high consumption with no other signal points at the instrument, not the engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

import numpy as np
from scipy.stats import chi2

from app.data.faults import CARDS, CYLINDER_FAULTS, ENGINE_FAULTS
from app.physics.channels import CHANNELS, QUANTITIES

THRESHOLD = 0.5  # below this confidence no diagnosis is opened
INTENSITY_MEAN, INTENSITY_SIGMA = 1.0, 0.7
INTENSITY_MIN = 0.3  # lighter than this is not a fault worth reporting
CYLINDER_SIGMA = {"pmax": 1.3, "pcomp": 1.2, "t_exh": 7.0}
# Every signature is an estimate: besides noise, it can be wrong by this fraction
SIGNATURE_ERROR = 0.25
# The hypothesis "none of the known faults": any deviation, several sigma wide, with a small prior
UNKNOWN = "unknown_anomaly"
UNKNOWN_PRIOR, UNKNOWN_SPREAD = 0.03, 4.0
# Signatures are uncalibrated templates: no diagnosis is presented as more certain than this
MAX_CONFIDENCE, MAX_CALIBRATED = 0.90, 0.95
# Instruments can be wrong in either direction: their signature is also tried with the sign reversed
TWO_SIDED = {"power_sensor_fault", "wrong_lcv"}
# When even the best explanation leaves residuals this unlikely, no known fault is presented as more than a moderate match
POOR_FIT_P, POOR_FIT_CAP = 0.01, 0.75
# Quantities that move in proportion to the air flowing
SCALED = {"pmax", "pcomp", "pscav", "dp_cooler", "dp_filter", "backpressure"}


@dataclass
class Finding:
    fault: str
    confidence: float
    intensity: float
    cost_g_kwh: float
    cylinder: int | None = None
    evidence: list[dict] = field(default_factory=list)


def _log_evidence(d: np.ndarray, signatures: np.ndarray, sigma: np.ndarray) -> tuple[float, np.ndarray]:
    """(Log) probability of the data with these faults, and the most likely intensity of each."""
    var = sigma**2
    k = signatures.shape[0]
    if k:
        var = var + ((SIGNATURE_ERROR * signatures) ** 2).sum(0)
    r = d - INTENSITY_MEAN * signatures.sum(0) if k else d
    base = -0.5 * np.sum(np.log(2 * np.pi * var))
    if not k:
        return float(base - 0.5 * np.sum(r**2 / var)), np.empty(0)
    # Woodbury: covariance = diag(var) + s² FᵀF
    a = np.eye(k) / INTENSITY_SIGMA**2 + (signatures / var) @ signatures.T
    b = (signatures / var) @ r
    delta = np.linalg.solve(a, b)
    _, logdet = np.linalg.slogdet(a * INTENSITY_SIGMA**2)
    return float(base - 0.5 * logdet - 0.5 * (np.sum(r**2 / var) - b @ delta)), INTENSITY_MEAN + delta


def observable(fault: str, channels) -> bool:
    """Can this fault really be recognised with the measured quantities? At least half its signature "weight" is needed."""
    weight = {k: (v / QUANTITIES[k].sigma) ** 2 for k, v in CARDS[fault].signature.items()}
    total = sum(weight.values())
    return bool(total) and sum(v for k, v in weight.items() if k in channels) >= total / 2


def _evidence(dev: dict[str, float], signature: dict[str, float]) -> list[dict]:
    """The signals that matter most for this fault: they really moved, in the expected direction."""
    out = []
    for k, expected in signature.items():
        s = dev.get(k)
        if s is None or not expected or s * expected <= 0:
            continue
        q = QUANTITIES[k]
        z = abs(s) / q.sigma
        if z >= 2:
            out.append({"key": k, "name": q.name, "delta": round(s, max(q.decimals, 1) if q.relative else q.decimals), "unit": q.unit, "weight": round(min(z, abs(expected) / q.sigma), 1)})
    return sorted(out, key=lambda p: -p["weight"])[:5]


def diagnose_engine(dev: dict[str, float], scale: float = 1.0, cap: float = MAX_CONFIDENCE) -> list[Finding]:
    """`scale`: at low load pressures and pressure drops move in proportion to the air flowing."""
    channels = [c for c in CHANNELS if c in dev]
    if len(channels) < 3:
        return []
    d = np.array([dev[c] for c in channels])
    possible = [i for i, s in enumerate(ENGINE_FAULTS) if observable(s.code, channels)]
    sigma = np.array([QUANTITIES[c].sigma for c in channels])
    f = np.array([[s.signature.get(c, 0.0) * (scale if c in SCALED else 1.0) for c in channels] for s in ENGINE_FAULTS])
    pi = np.array([s.frequency for s in ENGINE_FAULTS])
    log_pi, log_no = np.log(pi), np.log(1 - pi)
    hypotheses, scores, intensities = [], [], []
    for how_many in range(4):
        for combo in combinations(possible, how_many):
            idx = list(combo)
            prior = log_no.sum() + (log_pi - log_no)[idx].sum()
            flippable = [j for j, i in enumerate(idx) if ENGINE_FAULTS[i].code in TWO_SIDED]
            for flipped in ([], flippable) if flippable else ([],):
                signs = np.array([-1.0 if j in flipped else 1.0 for j in range(how_many)])
                ev, a = _log_evidence(d, f[idx] * signs[:, None], sigma)
                if how_many and a.min() < INTENSITY_MIN:
                    continue
                hypotheses.append(idx)
                # each direction of an instrument error takes half of its prior
                scores.append(ev + prior - (np.log(2) if flippable else 0.0))
                intensities.append(a * signs)
    best = int(np.argmax(scores))
    explained = intensities[best] @ f[hypotheses[best]] if hypotheses[best] else 0.0
    spread = sigma**2 + ((SIGNATURE_ERROR * f[hypotheses[best]]) ** 2).sum(0)
    if chi2.sf(float(np.sum((d - explained) ** 2 / spread)), len(channels)) < POOR_FIT_P:
        cap = min(cap, POOR_FIT_CAP)
    var_unknown = (UNKNOWN_SPREAD * sigma) ** 2
    scores.append(float(-0.5 * np.sum(np.log(2 * np.pi * var_unknown) + d**2 / var_unknown)) + log_no.sum() + np.log(UNKNOWN_PRIOR))
    p = np.exp(np.array(scores) - max(scores))
    p /= p.sum()
    unknown, p = float(p[-1]), p[:-1]
    found = []
    for i, s in enumerate(ENGINE_FAULTS):
        having = [(p[j], intensities[j][h.index(i)]) for j, h in enumerate(hypotheses) if i in h]
        if not having:
            continue
        confidence = sum(q for q, _ in having)
        if confidence >= THRESHOLD:
            a = sum(q * v for q, v in having) / confidence
            if evidence := _evidence(dev, {k: v * np.sign(a) for k, v in s.signature.items()}):  # without a clear signal nobody is accused
                found.append(Finding(s.code, float(min(confidence, cap)), float(a), float(max(a, 0.0) * s.signature.get("sfoc", 0.0)), evidence=evidence))
    if unknown >= THRESHOLD and (out := _out_of_range(dev)):
        found.append(Finding(UNKNOWN, float(min(unknown, cap)), 1.0, 0.0, evidence=out))
    return sorted(found, key=lambda t: -t.cost_g_kwh)


def _out_of_range(dev: dict[str, float]) -> list[dict]:
    """The readings furthest from normal, whatever the direction."""
    out = []
    for k, s in dev.items():
        q = QUANTITIES.get(k)
        if q and abs(s) / q.sigma >= 2:
            out.append({"key": k, "name": q.name, "delta": round(s, max(q.decimals, 1) if q.relative else q.decimals), "unit": q.unit, "weight": round(abs(s) / q.sigma, 1)})
    return sorted(out, key=lambda p: -p["weight"])[:5]


def match_tier(confidence: float) -> str:
    return "High match" if confidence >= 0.8 else "Moderate match" if confidence >= 0.65 else "Possible match"


def diagnose_cylinders(cylinders: list[dict], cap: float = MAX_CONFIDENCE) -> list[Finding]:
    """Each cylinder against the median of the others: a defect common to all is not confused with one cylinder's."""
    if len(cylinders) < 4:
        return []
    found = []
    for c in cylinders:
        deltas = {}
        for k in CYLINDER_SIGMA:
            others = [x[k] for x in cylinders if x is not c and x.get(k) is not None]
            if c.get(k) is not None and len(others) >= 3:
                deltas[k] = c[k] - float(np.median(others))
        if len(deltas) < 2:
            continue
        keys = list(deltas)
        d, sigma = np.array([deltas[k] for k in keys]), np.array([CYLINDER_SIGMA[k] for k in keys])
        ev0, _ = _log_evidence(d, np.empty((0, len(d))), sigma)
        scores, data = [ev0 + np.log(1 - sum(s.frequency for s in CYLINDER_FAULTS) / 4)], [(None, 0.0)]
        for s in CYLINDER_FAULTS:
            ev, a = _log_evidence(d, np.array([[s.cylinder_signature[k] for k in keys]]), sigma)
            if a[0] >= 0.4:
                scores.append(ev + np.log(s.frequency / 4))
                data.append((s, float(a[0])))
        p = np.exp(np.array(scores) - max(scores))
        p /= p.sum()
        j = int(np.argmax(p))
        s, a = data[j]
        if s is None or p[j] < THRESHOLD:
            continue
        names = {"pmax": ("Peak firing pressure (Pmax)", "bar", 1), "pcomp": ("Compression pressure (Pcomp)", "bar", 1), "t_exh": ("Exhaust temp. after valves", "°C", 0)}
        evidence = [
            {"key": k, "name": names[k][0], "delta": round(v, names[k][2]), "unit": names[k][1], "weight": round(abs(v) / CYLINDER_SIGMA[k], 1)}
            for k, v in deltas.items() if abs(v) > 2 * CYLINDER_SIGMA[k]
        ]
        found.append(Finding(s.code, float(min(p[j], cap)), a, a * s.signature.get("sfoc", 0.0), c["n"], sorted(evidence, key=lambda q: -q["weight"])))
    return sorted(found, key=lambda t: -t.cost_g_kwh)


def severity(t: Finding) -> str:
    if CARDS[t.fault].family == "measurement":
        return "medium"
    return "high" if t.cost_g_kwh >= 1.8 or t.fault == "leaking_exhaust_valve" else "medium" if t.cost_g_kwh >= 0.6 else "low"
