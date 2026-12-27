"""The real-vessel loop: engine limits, noon reports, measurements by hand, messages and verified savings."""

from datetime import timedelta

import pytest
from fastapi import HTTPException

from app import clock, models
from app.brain.plans import saved
from app.physics.curves import ShopCurve
from app.services import analysis, importer, mutations, noon, optimization, views


def new_vessel(db, **extra):
    return mutations.create_vessel(db, {"name": "Probe", "power_kw": 12000, "rpm": 100, "cylinders": 6, "dwt": 80000, "type": "bulk_carrier", "speed_knots": 14, **extra})


def by_hand(db, v, *, days_ago=1.0, load=0.7, sfoc=0.0, cylinder_hot=0.0, **extra):
    base = ShopCurve(v.engine.shop_test).all(load)
    values = {"load": load, "sfoc": base["sfoc"] + sfoc, "pmax": base["pmax"], "pcomp": base["pcomp"], "pscav": base["pscav"], "t_exh": base["t_exh"], "t_before_tc": base["t_before_tc"],
              "t_air": 25, "t_water": 25, "p_ambient": 1000}
    cylinders = [{"n": n, "pmax": base["pmax"], "pcomp": base["pcomp"], "t_exh": base["t_exh"] + (cylinder_hot if n == 3 else 0)} for n in range(1, 7)]
    return mutations.add_measurement(db, v, {"values": values, "cylinders": cylinders, "taken_at": (clock.now_utc() - timedelta(days=days_ago)).isoformat(), **extra})


def test_engine_limits_are_checked_and_used(db):
    v = new_vessel(db)
    by_hand(db, v)
    with pytest.raises(Exception) as bad:
        mutations.update_engine(db, v, {"firing_order": [1, 2, 3, 4, 5, 5]})
    assert bad.value.status_code == 422
    with pytest.raises(Exception) as bad:
        mutations.update_engine(db, v, {"technical_file_bounds": {"pmax": [2, 4]}})
    assert bad.value.status_code == 422
    assert any("Technical File" in w for w in optimization.caveats(db, v))
    mutations.update_engine(db, v, {"technical_file_bounds": {"pmax": [-2, 4]}, "technical_file_verified": True, "technical_file_ref": "TF-1"})
    assert not any("Technical File" in w for w in optimization.caveats(db, v))
    assert next(x for x in views.lever_dicts(v.engine) if x["key"] == "pmax")["max"] == 4


def test_noon_reports_reach_hull_and_rating(db):
    v = new_vessel(db)
    by_hand(db, v)
    f = importer.save_file(db, "noon.csv", noon.sample(v, 45).encode())
    assert f.content["kind"] == "noon" and importer.vessel_of(db, f) is v
    assert importer.import_file(db, f, v)["created"] == 45
    d = next(x for x in views.active_diagnoses(db, v.id) if x.fault == "fouled_hull")
    assert views.summary(db, v, views.prices(db))["cii"]
    again = importer.save_file(db, "again.csv", noon.sample(v, 45).encode())
    assert importer.import_file(db, again, v)["skipped"] == 45
    job = mutations.create_intervention(db, v, diagnosis=d)
    mutations.update_intervention(db, job, {"status": "done"})
    job.completed_at = clock.now_utc() - timedelta(days=12)
    for r in db.query(models.NoonReport).filter(models.NoonReport.vessel_id == v.id, models.NoonReport.day > clock.today() - timedelta(days=12)):
        r.slip_pct = 1.5
    analysis.check_hull(db, v, clock.now_utc())
    assert d.status == "resolved" and db.query(models.Saving).filter_by(source_id=job.id).one().t_day > 0


def test_deleting_and_flagging_take_the_diagnosis_back(db):
    v = new_vessel(db)
    by_hand(db, v, days_ago=3)
    assert not views.active_diagnoses(db, v.id)
    m = by_hand(db, v, days_ago=2, cylinder_hot=45)
    assert [d.cylinder for d in views.active_diagnoses(db, v.id)] == [3]
    mutations.flag_measurement(db, v, m, True, "thermocouple")
    assert not views.active_diagnoses(db, v.id) and m.analysis["reliable"] is False
    with pytest.raises(HTTPException):
        optimization.ready(db, v)
    mutations.flag_measurement(db, v, m, False)
    assert views.active_diagnoses(db, v.id)
    mutations.delete_measurement(db, v, m)
    assert not views.active_diagnoses(db, v.id)


def test_a_saving_is_provisional_until_a_second_reading(db):
    v = new_vessel(db)
    by_hand(db, v, days_ago=5, sfoc=2)
    o = optimization.calculate(db, v)
    o.recommended, o.status, o.applied_at = {"pmax": 2.0}, "applied", clock.now_utc() - timedelta(days=4)
    db.flush()
    by_hand(db, v, days_ago=3, sfoc=0.2, adjustments={"pmax": 2.0})
    s = db.query(models.Saving).filter_by(source_id=o.id).one()
    assert s.confidence_status == "provisional" and s.n_after == 1
    account = views.savings(db, v.id)
    assert account["provisional_usd_day"] == account["usd_day"] > 0
    assert "no verified savings yet" in saved(account) and "provisional" in saved(account)
    first = s.ci_95_g_kwh
    by_hand(db, v, days_ago=2, sfoc=0.1, adjustments={"pmax": 2.0})
    assert s.confidence_status == "confirmed" and s.n_after == 2 and s.ci_95_g_kwh < first
    account = views.savings(db, v.id)
    assert account["provisional_usd_day"] == 0 and "already verified" in saved(account) and "provisional" not in saved(account)


def test_messages_and_engine_routes(db):
    from fastapi.testclient import TestClient

    from app.main import app

    v = new_vessel(db)
    by_hand(db, v)
    db.commit()
    c = TestClient(app)
    assert c.patch(f"/api/v1/vessels/{v.id}/engine", json={"pmax": 190}).json()["engine_card"]["limits"]["pmax"] == 190
    assert c.patch(f"/api/v1/vessels/{v.id}/engine", json={"pmax": 5}).status_code == 422
    mid = c.post("/api/v1/messages", json={"vessel_id": v.id}).json()["id"]
    assert c.patch(f"/api/v1/messages/{mid}", json={"status": "sent"}).json()["sent_at"]
    assert c.get(f"/api/v1/messages?vessel_id={v.id}").json()[0]["status"] == "sent"
    assert c.get("/api/v1/noon-template.csv").status_code == 200


def test_full_demo_reset_keeps_real_vessels(db):
    from fastapi.testclient import TestClient

    from app import models
    from app.main import app
    from app.services import mutations, views

    client = TestClient(app)
    bora = client.post("/api/v1/vessels", json={"name": "Bora", "power_kw": 12000, "rpm": 100, "dwt": 80000, "type": "bulk_carrier", "speed_knots": 14}).json()["id"]
    chat = client.get("/api/v1/chats").json()[0]["id"]
    client.post(f"/api/v1/chats/{chat}/messages", json={"text": "how is the fleet?"})
    client.post("/api/v1/reports", json={})
    mutations.set_price(db, "price_mgo", 1234)
    db.commit()
    assert client.post("/api/v1/demo/reset", json={}).json()["vessels"] == 9
    db.expire_all()
    assert db.get(models.Vessel, bora).name == "Bora" and views.prices(db)["price_mgo"] != 1234
    assert client.get(f"/api/v1/chats/{chat}").json()["messages"] == [] and client.get("/api/v1/reports").json() == []


def test_sample_shop_test_can_be_imported(db):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    data = client.get("/api/v1/sample-shop-test.csv").content
    f = client.post("/api/v1/files", files={"file": ("shop.csv", data, "text/csv")}).json()
    r = client.post(f"/api/v1/files/{f['id']}/import", json={"vessel_id": "tramontana", "shop_test": True})
    assert r.status_code == 200, r.text


def test_read_only_demo_changes_nothing(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app import models
    from app.config import settings
    from app.main import app

    monkeypatch.setattr(settings(), "demo_readonly", True)
    client = TestClient(app)
    assert client.patch("/api/v1/settings", json={"key": "price_mgo", "value": 999}).status_code == 403
    assert client.delete("/api/v1/vessels/ostro").status_code == 403
    chat = client.get("/api/v1/chats").json()[0]["id"]
    assert client.post(f"/api/v1/chats/{chat}/messages", json={"text": "set the VLSFO price to 900"}).status_code == 200
    assert client.post(f"/api/v1/chats/{chat}/messages", json={"text": "why is Libeccio burning so much?"}).json()["message"]["cards"]
    assert not db.query(models.Action).filter(models.Action.status.in_(("executed", "confirmed"))).count()
