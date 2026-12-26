"""The pages: every API route answers, and files make the full round trip."""

from app import models


def test_reads(client):
    for u in ("status", "today", "fleet", "vessels/libeccio", "vessels/libeccio/trend", "vessels/libeccio/trend?quantity=slip", "vessels/libeccio/curve",
              "vessels/libeccio/measurements", "vessels/libeccio/measurements.csv", "diagnoses", "diagnoses?closed=true", "optimizations", "interventions", "files",
              "template.csv", "sample.csv", "reports", "settings", "glossary", "chats", "actions", "memories"):
        r = client.get(f"/api/v1/{u}")
        assert r.status_code == 200, (u, r.text[:200])


def test_another_site_cannot_write(client):
    r = client.post("/api/v1/chats", json={}, headers={"origin": "https://example.com"})
    assert r.status_code == 403 and r.json()["error"]["message"]
    assert client.post("/api/v1/chats", json={}, headers={"origin": "http://localhost:3000"}).status_code == 200


def test_sample_file(client, db):
    csv = client.get("/api/v1/sample.csv?vessel_id=tramontana").content
    f = client.post("/api/v1/files", files={"file": ("measurement.csv", csv, "text/csv")}).json()
    assert f["measurements"] == 1 and f["vessel_id"] == "tramontana" and not f["ignored"], f
    r = client.post(f"/api/v1/files/{f['id']}/import", json={"vessel_id": "tramontana"}).json()
    assert r["status"] == "imported", r
    d = client.get("/api/v1/vessels/tramontana").json()
    assert d["measurement"]["source"] == "file" and "turbine" in d["problems"][0]["name"].lower()
    assert client.post(f"/api/v1/files/{f['id']}/import", json={"vessel_id": "tramontana"}).status_code == 409


def test_file_in_chat(client):
    chat = client.post("/api/v1/chats", json={}).json()["id"]
    csv = client.get("/api/v1/sample.csv?vessel_id=ostro").content
    f = client.post("/api/v1/files", files={"file": ("m.csv", csv, "text/csv")}, data={"chat_id": chat}).json()
    r = client.post(f"/api/v1/chats/{chat}/messages", json={"text": "", "attachments": [f["id"]]}).json()["message"]
    assert r["actions"][0]["kind"] == "import_file" and r["actions"][0]["status"] == "pending"
    a = client.post(f"/api/v1/actions/{r['actions'][0]['action_id']}/confirm").json()
    assert a["status"] == "confirmed"


def test_wrong_file(client):
    r = client.post("/api/v1/files", files={"file": ("x.csv", b"hello;world\n1;2\n", "text/csv")})
    assert r.status_code == 422 and r.json()["error"]["message"]


def test_every_template_header_is_recognised():
    from app.services.importer import TEMPLATE_CSV, _recognise

    assert [h for h in TEMPLATE_CSV.strip().split(",") if _recognise(h) is None] == []


def test_italian_and_english_files_still_read(client):
    """Regression: files with Italian headers and decimal commas keep working next to the English ones."""
    italian = ("Nave;Data;Carico (%);Potenza (kW);Consumo specifico (g/kWh);Pmax (bar);Pcomp (bar);Pressione aria di lavaggio (bar abs);Pmax cil 1;Pmax cil 3\n"
               "Ostro;05/01/2026;70;5800;171,4;150,5;128;2,9;150,2;149,8\n")
    english = ("Vessel,Date,Load (%),Power (kW),SFOC (g/kWh),Pmax (bar),Pcomp (bar),Scav. air press. (bar abs),Pmax cyl 1,Pmax cyl 3\n"
               "Ostro,2026-01-05,70,5800,171.4,150.5,128,2.9,150.2,149.8\n")
    out = []
    for text in (italian, english):
        f = client.post("/api/v1/files", files={"file": ("m.csv", text.encode(), "text/csv")}).json()
        assert f["measurements"] == 1 and not f["ignored"] and f["vessel_id"] == "ostro", f
        out.append([c["as"] for c in f["columns"]])
    assert out[0] == out[1]


def test_real_vessel_and_shop_test(client):
    v = client.post("/api/v1/vessels", json={"name": "Bora", "power_kw": 12000, "rpm": 90, "cylinders": 6}).json()
    bench = "Carico (%);SFOC (g/kWh);Pmax (bar);Pcomp (bar);Pscav (bar abs)\n50;170;135;105;2,5\n75;166;165;140;3,5\n100;169;180;165;4,3\n"
    f = client.post("/api/v1/files", files={"file": ("shop.csv", bench.encode(), "text/csv")}).json()
    r = client.post(f"/api/v1/files/{f['id']}/import", json={"vessel_id": v["id"], "shop_test": True})
    assert r.status_code == 200, r.text
    line = client.get(f"/api/v1/vessels/{v['id']}/curve").json()["line"]
    assert min(p["value"] for p in line) < 167
    assert client.post(f"/api/v1/vessels/{v['id']}/optimize", json={}).status_code == 409


def test_optimize_from_the_page(client):
    o = client.post("/api/v1/vessels/scirocco/optimize", json={"load": 0.7}).json()
    assert o["changes"] and o["steps"] and o["latest"]
    a = client.post(f"/api/v1/optimizations/{o['id']}/apply").json()
    assert a["status"] in ("applied", "verified")
    assert client.post(f"/api/v1/optimizations/{o['id']}/apply").status_code == 409


def test_inbox(db, tmp_path, client):
    from app.services import inbox

    (tmp_path / "libeccio.csv").write_bytes(client.get("/api/v1/sample.csv?vessel_id=libeccio").content)
    (tmp_path / "broken.csv").write_text("nothing")
    seen = {}
    inbox.check(tmp_path, seen)
    assert (tmp_path / "libeccio.csv").exists(), "on the first round it waits for the copy to finish"
    inbox.check(tmp_path, seen)
    assert (tmp_path / "processed" / "libeccio.csv").exists() and (tmp_path / "review" / "broken.csv").exists()
    db.expire_all()
    assert {f.status for f in db.query(models.ImportedFile)} == {"imported", "error"}


def test_demo_reset(client):
    client.delete("/api/v1/vessels/ostro")
    assert client.post("/api/v1/demo/reset").json()["vessels"] == 8


def test_after_a_reset_it_can_be_done_again(client, db):
    """A file already imported is no longer "already done" after restarting the demo."""
    csv = client.get("/api/v1/sample.csv?vessel_id=levante").content
    chat = client.post("/api/v1/chats", json={}).json()["id"]

    def send():
        f = client.post("/api/v1/files", files={"file": ("p.csv", csv, "text/csv")}, data={"chat_id": chat}).json()
        return client.post(f"/api/v1/chats/{chat}/messages", json={"text": "", "attachments": [f["id"]]}).json()["message"]

    a = next(x for x in send()["actions"] if x["status"] == "pending")
    assert client.post(f"/api/v1/actions/{a['action_id']}/confirm").status_code == 200
    client.post("/api/v1/demo/reset")
    db.expire_all()
    assert client.post(f"/api/v1/actions/{a['action_id']}/undo").status_code == 409
    assert any(x["status"] == "pending" for x in send()["actions"])
