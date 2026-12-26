"""Le pagine: ogni strada dell'API risponde, e i file fanno il giro completo."""

from app import models


def test_letture(client):
    for u in ("stato", "oggi", "flotta", "navi/libeccio", "navi/libeccio/andamento", "navi/libeccio/andamento?grandezza=scorrimento", "navi/libeccio/curva", "navi/libeccio/misure", "navi/libeccio/misure.csv", "diagnosi", "diagnosi?chiuse=true",
              "ottimizzazioni", "interventi", "file", "modello.csv", "esempio.csv", "rapporti", "impostazioni", "glossario", "chat", "azioni", "ricordi"):
        r = client.get(f"/api/v1/{u}")
        assert r.status_code == 200, (u, r.text[:200])
    assert "simulazione" not in client.get("/api/v1/navi/libeccio").text


def test_un_altro_sito_non_scrive(client):
    assert client.post("/api/v1/chat", json={}, headers={"origin": "https://esempio.it"}).status_code == 403
    assert client.post("/api/v1/chat", json={}, headers={"origin": "http://localhost:3000"}).status_code == 200


def test_file_di_prova(client, db):
    csv = client.get("/api/v1/esempio.csv?nave_id=tramontana").content
    f = client.post("/api/v1/file", files={"file": ("misura.csv", csv, "text/csv")}).json()
    assert f["misure"] == 1 and f["nave_id"] == "tramontana" and not f["ignorate"], f
    r = client.post(f"/api/v1/file/{f['id']}/importa", json={"nave_id": "tramontana"}).json()
    assert r["stato"] == "importato", r
    d = client.get("/api/v1/navi/tramontana").json()
    assert d["misura"]["origine"] == "file" and "turbina" in d["problemi"][0]["nome"].lower()
    assert client.post(f"/api/v1/file/{f['id']}/importa", json={"nave_id": "tramontana"}).status_code == 409


def test_file_in_chat(client):
    chat = client.post("/api/v1/chat", json={}).json()["id"]
    csv = client.get("/api/v1/esempio.csv?nave_id=ostro").content
    f = client.post("/api/v1/file", files={"file": ("m.csv", csv, "text/csv")}, data={"chat_id": chat}).json()
    r = client.post(f"/api/v1/chat/{chat}/messaggi", json={"testo": "", "allegati": [f["id"]]}).json()["messaggio"]
    assert r["azioni"][0]["tipo"] == "importa_file" and r["azioni"][0]["stato"] == "in_attesa"
    a = client.post(f"/api/v1/azioni/{r['azioni'][0]['azione_id']}/conferma").json()
    assert a["stato"] == "confermata"


def test_file_sbagliato(client):
    r = client.post("/api/v1/file", files={"file": ("x.csv", b"ciao;mondo\n1;2\n", "text/csv")})
    assert r.status_code == 422 and r.json()["error"]["message"]


def test_nave_vera_e_prova_al_banco(client):
    n = client.post("/api/v1/navi", json={"nome": "Bora", "potenza_kw": 12000, "giri": 90, "cilindri": 6}).json()
    banco = "Carico (%);SFOC (g/kWh);Pmax (bar);Pcomp (bar);Pscav (bar abs)\n50;170;135;105;2,5\n75;166;165;140;3,5\n100;169;180;165;4,3\n"
    f = client.post("/api/v1/file", files={"file": ("banco.csv", banco.encode(), "text/csv")}).json()
    r = client.post(f"/api/v1/file/{f['id']}/importa", json={"nave_id": n["id"], "banco": True})
    assert r.status_code == 200, r.text
    linea = client.get(f"/api/v1/navi/{n['id']}/curva").json()["linea"]
    assert min(p["valore"] for p in linea) < 167
    assert client.post(f"/api/v1/navi/{n['id']}/ottimizza", json={}).status_code == 409


def test_ottimizza_dalla_pagina(client):
    o = client.post("/api/v1/navi/scirocco/ottimizza", json={"carico": 0.7}).json()
    assert o["cambia"] and o["passi"] and o["ultima"]
    a = client.post(f"/api/v1/ottimizzazioni/{o['id']}/applica").json()
    assert a["stato"] in ("applicata", "verificata")
    assert client.post(f"/api/v1/ottimizzazioni/{o['id']}/applica").status_code == 409


def test_cartella(db, tmp_path, client):
    from app.servizi import cartella

    (tmp_path / "libeccio.csv").write_bytes(client.get("/api/v1/esempio.csv?nave_id=libeccio").content)
    (tmp_path / "rotto.csv").write_text("niente")
    viste = {}
    cartella.controlla(tmp_path, viste)
    assert (tmp_path / "libeccio.csv").exists(), "al primo giro aspetta che la copia sia finita"
    cartella.controlla(tmp_path, viste)
    assert (tmp_path / "letti" / "libeccio.csv").exists() and (tmp_path / "da_controllare" / "rotto.csv").exists()
    db.expire_all()
    assert {f.stato for f in db.query(models.FileImportato)} == {"importato", "errore"}


def test_ripristina(client):
    client.delete("/api/v1/navi/ostro")
    assert client.post("/api/v1/demo/ripristina").json()["navi"] == 8


def test_dopo_il_ripristino_si_puo_rifare(client, db):
    """Un file già importato, dopo aver ricominciato la prova, non è più «già fatto»."""
    csv = client.get("/api/v1/esempio.csv?nave_id=levante").content
    chat = client.post("/api/v1/chat", json={}).json()["id"]

    def manda():
        f = client.post("/api/v1/file", files={"file": ("p.csv", csv, "text/csv")}, data={"chat_id": chat}).json()
        return client.post(f"/api/v1/chat/{chat}/messaggi", json={"testo": "", "allegati": [f["id"]]}).json()["messaggio"]

    a = next(x for x in manda()["azioni"] if x["stato"] == "in_attesa")
    assert client.post(f"/api/v1/azioni/{a['azione_id']}/conferma").status_code == 200
    client.post("/api/v1/demo/ripristina")
    db.expire_all()
    assert client.post(f"/api/v1/azioni/{a['azione_id']}/annulla").status_code == 409
    assert any(x["stato"] == "in_attesa" for x in manda()["azioni"])
