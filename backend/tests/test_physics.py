"""Physics and diagnosis, against published values and against faults put on purpose into the simulator."""

import pytest

from app import models
from app.data.faults import CARDS
from app.physics import costs, iso, simulator
from app.physics import diagnostics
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


# ------------------------------------------------------------------------------------------------------------ ISO, costs, CII

TROPICS = {"t_air": 42.0, "t_water": 32.0, "p_ambient": 990.0, "lcv": 40_600.0}
ARCTIC = {"t_air": 5.0, "t_water": 4.0, "p_ambient": 1030.0, "lcv": 42_200.0}
VALUES = {"sfoc": 171.0, "pmax": 148.0, "pcomp": 120.0, "pscav": 2.9, "t_exh": 340.0, "t_before_tc": 420.0, "t_after_tc": 240.0, "tc_speed": 14_000.0, "backpressure": 420.0}


@pytest.mark.parametrize("ambient", [TROPICS, ARCTIC])
@pytest.mark.parametrize("adjusted", [True, False])
def test_iso_round_trip(ambient, adjusted):
    mode = {"adjusted": adjusted, "backpressure_offset": 200.0}
    back = iso.to_iso(iso.from_iso(VALUES, ambient, **mode), **mode)
    for k, v in VALUES.items():
        assert back[k] == pytest.approx(v, abs=1e-6), k


def test_iso_modes_and_barometer():
    hot = {"t_air": 35.0, "t_water": 25.0, "p_ambient": 1000.0}
    assert iso.sfoc_factor(35, 25, 1000) == pytest.approx(1.0071)
    assert iso.sfoc_factor(35, 25, 1000, adjusted=True) == pytest.approx(1.0020)
    assert iso.sfoc_factor(25, 35, 1000, adjusted=True) == pytest.approx(1.0060)
    low = iso.to_iso({**hot, "t_air": 25.0, "p_ambient": 980.0, "pmax": 147.0})
    assert low["pmax"] == pytest.approx(147.0 * 1000 / 980)


def test_structural_back_pressure_only_when_declared():
    engine = models.Engine(control="electronic", limits={})
    assert iso.structural_backpressure(engine) == 0 and iso.uses_adjusted_pmax(engine)
    engine.limits = {"baseline_backpressure_mmh2o": 600, "iso_pmax_mode": "unadjusted"}
    assert iso.structural_backpressure(engine) == 300 and not iso.uses_adjusted_pmax(engine)
    out = iso.to_iso({"sfoc": 170.0, "backpressure": 640.0}, backpressure_offset=300)
    assert out["sfoc"] == pytest.approx(169.5) and out["backpressure"] == pytest.approx(340)  # 40 mmH2O of fouling stay


def test_cooler_temperatures_give_dt_and_find_the_fouled_cooler(db):
    from app.services import importer

    vessel = db.get(models.Vessel, "levante")
    engine = vessel.engine
    engine.simulation = {**engine.simulation, "faults": [{"code": "fouled_air_cooler", "intensity": 1.2}]}
    v, c = simulator.measure(engine, 0.7, {}, {"t_air": 30, "t_water": 25, "p_ambient": 1010}, 3)
    dt = v.pop("dt_cooler")
    v["t_scav"] = v["t_water"] + dt
    result, found = analysis.analyse(engine, v, c, 0.7, {})
    assert iso.DERIVED_DT in result["warnings"] and "fouled_air_cooler" in [f.fault for f in found]
    values, _ = importer.complete(engine, {"values": {"load": 0.7, "t_scav": 45.0, "t_water": 25.0, "sfoc": 170.0}})
    assert values["dt_cooler"] == 20.0
    values, note = iso.derive_dt_cooler({"t_scav": 24.0, "t_water": 25.0})
    assert "dt_cooler" not in values and note == iso.BAD_SCAV


@pytest.mark.parametrize("kind, dwt, required, boundaries", [
    ("bulk_carrier", 180_000, 4745 * 180_000**-0.622, (0.86, 1.18)),
    ("bulk_carrier", 300_000, 4745 * 279_000**-0.622, (0.86, 1.18)),
    ("container_ship", 142_000, 1984 * 142_000**-0.489, (0.83, 1.19)),
    ("oil_tanker", 299_000, 5247 * 299_000**-0.610, (0.82, 1.28)),
    ("gas_carrier", 45_000, 8104 * 45_000**-0.639, (0.85, 1.25)),
    ("gas_carrier", 75_000, 1.4405e11 * 75_000**-2.071, (0.81, 1.44)),
    ("lng_carrier", 95_000, 1.4479e14 * 95_000**-2.673, (0.78, 1.37)),
    ("lng_carrier", 110_000, 9.827, (0.89, 1.13)),
    ("lng_carrier", 50_000, 1.4479e14 * 65_000**-2.673, (0.78, 1.37)),
])
def test_cii_reference_lines(kind, dwt, required, boundaries):
    a, c, capacity, b = costs.reference_line(kind, dwt)
    assert a * capacity**-c == pytest.approx(required) and (b[0], b[-1]) == boundaries
    r = costs.cii(kind, dwt, "VLSFO", 20_000, 60_000, 2026)
    assert r["required"] == pytest.approx(required * 0.89, abs=1e-3)  # MEPC.400(83): 11% in 2026
    assert r["attained"] == pytest.approx(20_000 * 1e6 * 3.151 / (dwt * 60_000), abs=1e-3)


def test_cii_undefined_type():
    assert costs.cii("other", 50_000, "VLSFO", 1000, 1000, 2026) is None


def test_eu_co2_and_fueleu():
    assert costs.co2e_per_tonne("VLSFO") == pytest.approx(3.151 + 0.00005 * 28 + 0.00018 * 265)
    assert costs.co2e_per_tonne("LNG", "diesel_2s") < costs.co2e_per_tonne("LNG", "otto_2s") < costs.co2e_per_tonne("LNG", "otto_4s")
    assert costs.co2e_per_tonne("LNG", "otto_2s") == pytest.approx(0.983 * (2.75 + 0.00011 * 265) + 0.017 * 28)
    p = {**costs.DEFAULTS}
    vlsfo = (92.99 - 91.16 * 0.98) * 41_700 / 1e6 * 100 * p["eur_usd_rate"]
    assert costs.fueleu_usd_per_tonne("VLSFO", p, 2026) == pytest.approx(vlsfo)
    assert costs.fueleu_usd_per_tonne("VLSFO", p, 2030) > vlsfo
    assert costs.fueleu_usd_per_tonne("LNG", p, 2026, "diesel_2s") < 0
    assert costs.fueleu_usd_per_tonne("VLSFO", {**p, "fueleu_surplus_eur_tco2e": 200}, 2026) == pytest.approx(2 * vlsfo)


def test_cylinder_chart_matches_the_diagnosis(db):
    from app.services import views

    for m in db.query(models.Measurement).filter_by(vessel_id="maestrale").order_by(models.Measurement.taken_at.desc()).limit(1):
        chart = {c["n"]: c for c in views.cylinders(m)}
        for f in diagnostics.diagnose_cylinders(m.cylinders):
            for e in f.evidence:
                assert chart[f.cylinder][f"{e['key']}_delta"] == pytest.approx(e["delta"], abs=0.5 if e["key"] == "t_exh" else 0.05)


def test_contradictory_readings_are_an_unknown_anomaly():
    dev = {"sfoc": 0.0, "pmax": 12.0, "pcomp": 0.0, "pscav": -0.3, "t_exh": 50.0, "t_before_tc": 0.0, "tc_speed": 0.0}
    found = diagnostics.diagnose_engine(dev)
    assert diagnostics.UNKNOWN in [f.fault for f in found]
    assert all(f.confidence <= 0.7 for f in found if f.fault != diagnostics.UNKNOWN)


def test_confidence_is_capped(db):
    engine = db.get(models.Vessel, "levante").engine
    engine.simulation = {**engine.simulation, "faults": [{"code": "fouled_air_cooler", "intensity": 1.3}]}
    v, c = simulator.measure(engine, 0.7, {}, {"t_air": 30, "t_water": 25, "p_ambient": 1010}, 3)
    assert max(f.confidence for f in analysis.analyse(engine, v, c, 0.7, {})[1]) == pytest.approx(0.90)
    engine.limits = {**engine.limits, "calibrated_signatures": True}
    assert 0.90 < max(f.confidence for f in analysis.analyse(engine, v, c, 0.7, {})[1]) <= 0.95


def test_fleet_waste_ties_out_with_the_open_problems(db):
    from app.services import views

    t = views.fleet(db)["totals"]
    assert t["attributed_usd_day"] + t["unexplained_usd_day"] == t["waste"]["usd_day"]
    d = next(x for x in (views.diagnosis_dict(db, d) for d in views.active_diagnoses(db, "libeccio")) if x["family"] != "measurement")
    assert d["cost"]["usd_day_low"] < d["cost"]["usd_day"] < d["cost"]["usd_day_high"] and d["match"] == "High match"
