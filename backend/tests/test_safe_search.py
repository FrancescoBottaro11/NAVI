"""Settings search on real vessels: measured limits, hard bounds, honest uncertainty, no crash away from the data."""

from datetime import timedelta

import numpy as np
import pytest

from app import clock, models
from app.physics.curves import ShopCurve
from app.physics.gp import GaussianProcess
from app.services import analysis, mutations, optimization


def real_vessel(db, *, load=0.70, d_pmax=9.0, d_t=32.0, d_tc=0.0, adjustments=None, **limits):
    v = mutations.create_vessel(db, {"name": "Probe", "power_kw": 12000, "rpm": 100, "cylinders": 6})
    if limits:
        v.engine.limits = {**v.engine.limits, **limits}
    base = ShopCurve(v.engine.shop_test).all(load)
    values = {**base, "pmax": base["pmax"] + d_pmax, "t_before_tc": base["t_before_tc"] + d_t, "tc_speed": base["tc_speed"] * (1 + d_tc / 100), "t_air": 25.0, "t_water": 25.0, "p_ambient": 1000.0}
    m = models.Measurement(id=analysis.new_id("mis"), vessel_id=v.id, taken_at=clock.now_utc() - timedelta(days=1), source="file", load=load, values=values, cylinders=[],
                           adjustments=adjustments or {}, created_at=clock.now_utc())
    db.add(m)
    db.flush()
    analysis.record(db, v, m)
    m.analysis = {**m.analysis, "reliable": True}
    db.flush()
    return v, m


def test_limits_learn_from_what_was_measured(db):
    v, m = real_vessel(db, adjustments={"pmax": 5.0})
    v.engine.adjustments = {"pmax": 5.0}
    o = optimization.calculate(db, v)
    p = optimization.problem(v, m)
    seen = optimization.observed(p, m).constraints
    c = {x["key"]: x for x in o.constraints}
    for key in ("pmax_high", "t_before_tc"):
        assert c[key]["before"] == pytest.approx(seen[key], abs=1.0)
    assert o.chart["advice_confidence"] < 0.6  # nowhere near the 98% the twin alone would claim


def test_load_far_from_the_data(db):
    v, _ = real_vessel(db, d_pmax=0, d_t=0)
    o = optimization.calculate(db, v, 0.50)
    assert "No direct measurements within ±10% of 50% load (closest: 70%)" in o.chart["warnings"][0]
    with pytest.raises(Exception) as err:
        optimization.calculate(db, v, 0.35)
    assert err.value.status_code == 409 and "70%" in str(err.value.detail)


def test_one_measurement_keeps_the_baseline_and_proposes_a_step(db):
    v, _ = real_vessel(db, d_pmax=0, d_t=0)
    o = optimization.calculate(db, v)
    assert o.chart["mode"] == "trial_campaign" and o.recommended == o.baseline and o.saving_g_kwh == 0
    trial = o.chart["next_trial"]
    assert trial and any(trial["x"][k] != o.baseline[k] for k in o.baseline) and o.chart["prior_dominated"]
    assert abs(trial["x"]["pmax"]) <= 4.0  # no Technical File: cautious range
    again = optimization.calculate(db, v)
    assert again.chart["next_trial"] == trial


def test_technical_file_bounds_are_never_left(db):
    v, _ = real_vessel(db, d_pmax=0, d_t=0, technical_file_bounds={"pmax": [-1.0, 1.5], "exhaust_open": [-0.5, 0.0]}, technical_file_verified=True)
    o = optimization.calculate(db, v)
    for x in [o.recommended, o.chart["next_trial"]["x"], *[t["x"] for t in o.trials]]:
        assert -1.0 <= x["pmax"] <= 1.5 and -0.5 <= x["exhaust_open"] <= 0
    with pytest.raises(Exception) as err:
        optimization.simulate(db, v, {"pmax": 3})
    assert err.value.status_code == 422
    nox = next(c for c in o.constraints if c["key"] == "nox")
    assert nox["source"] == "analytical_unmeasured" and "ci_high" not in nox


def test_turbo_speed_and_temperature_at_ninety_percent(db):
    v, m = real_vessel(db, load=0.60, d_pmax=0, d_t=0, d_tc=2.5, tc_speed=17000)
    p = optimization.problem(v, m)
    assert optimization.observed(p, m).constraints["tc_speed"] == pytest.approx(p.tc_at_90 * 1.025, rel=1e-3)
    curve = ShopCurve(v.engine.shop_test)
    assert p.t_rise90 == pytest.approx(curve.at("t_before_tc", 0.9) - curve.at("t_before_tc", 0.6))


def test_demo_limits_and_repeatable_search(db):
    for v in db.query(models.Vessel).filter_by(is_demo=True):
        assert v.engine.limits["nox"] == (17.0 if v.year < 2011 else 14.4)
    v = db.get(models.Vessel, "scirocco")
    a, b = optimization.calculate(db, v), optimization.calculate(db, v)
    assert (a.recommended, a.saving_g_kwh, a.uncertainty_g_kwh, a.trials) == (b.recommended, b.saving_g_kwh, b.uncertainty_g_kwh, b.trials)


def test_uncertainty_does_not_collapse():
    rng = np.random.default_rng(1)
    x = rng.uniform(0, 1, (4, 3))
    gp = GaussianProcess(3, noise=0.2, scale=0.8).fit(x, rng.normal(0, 0.2, 4))
    probe = rng.uniform(0, 1, (50, 3))
    _, s = gp.predict(probe)
    assert s.min() >= 0.25 * 0.8 - 1e-9
