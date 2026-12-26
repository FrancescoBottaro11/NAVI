"""Physics and diagnosis, against published values and against faults put on purpose into the simulator."""

import pytest

from app import models
from app.data.faults import CARDS
from app.physics import costs, simulator
from app.services import analysis


def test_cost_per_tonne():
    p = {**costs.DEFAULTS}
    assert costs.cost_per_tonne("VLSFO", 0, p) == pytest.approx(p["price_vlsfo"])
    assert costs.cost_per_tonne("VLSFO", 1, p) > p["price_vlsfo"] + 250


@pytest.mark.parametrize("fault", ["air_filter", "fouled_compressor", "fouled_turbine", "fouled_air_cooler", "high_backpressure", "retarded_injection", "power_sensor_fault"])
def test_finds_the_fault(db, fault):
    engine = db.get(models.Vessel, "levante").engine
    amb = {"t_air": 31, "t_water": 24, "p_ambient": 1011, "lcv": 41200}
    right = 0
    for seed in range(10):
        engine.simulation = {**engine.simulation, "faults": [{"code": fault, "intensity": 1.2}]}
        v, c = simulator.measure(engine, 0.7, {}, amb, seed)
        right += fault in [f.fault for f in analysis.analyse(engine, v, c, 0.7, {})[1]]
    assert right >= 9, (CARDS[fault].name, right)


def test_healthy_engine_raises_no_alarm(db):
    engine = db.get(models.Vessel, "levante").engine
    engine.simulation = {**engine.simulation, "faults": []}
    false_alarms = 0
    for seed in range(30):
        v, c = simulator.measure(engine, 0.65, {}, {"t_air": 28, "t_water": 26, "p_ambient": 1010, "lcv": 42000}, seed)
        false_alarms += bool(analysis.analyse(engine, v, c, 0.65, {})[1])
    assert false_alarms <= 1
