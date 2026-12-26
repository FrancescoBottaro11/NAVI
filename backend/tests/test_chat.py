"""La chat dall'inizio alla fine, con il cervello locale: ogni prova passa dal ciclo vero, dal registro e dal database."""

import pytest

from app import models
from app.motore import chats


def tipi(r):
    return [s["tipo"] for s in r["schede"]]


def stati(r):
    return [(a["tipo"], a["stato"]) for a in r["azioni"]]


@pytest.mark.parametrize("domanda, scheda, parola", [
    ("Come va la flotta?", "classifica", "Grecale"),
    ("perché la libecio consuma cosi tanto?", "diagnosi", "refrigerante"),
    ("che problemi ci sono?", "diagnosi", "problemi aperti"),
    ("qual è il problema più grave?", "diagnosi", "Grecale"),
    ("come sta la Levante", "nave", "in ordine"),
    ("mostrami i cilindri della Maestrale", "cilindri", "cilindro 4"),
    ("andamento del consumo della Tramontana negli ultimi 6 mesi", "grafico", "salito"),
    ("confronta Libeccio e Scirocco", "confronto", "Libeccio"),
    ("che differenza c'è tra Scirocco e Ostro?", "confronto", "Scirocco"),
    ("a che carico conviene navigare con la Libeccio?", "curva", "% di carico"),
    ("ottimizza la Scirocco", "regolazione", "La applico?"),
    ("e se alzo la pressione massima della Scirocco di 3 bar?", "simulazione", "g/kWh in meno"),
    ("quanto stiamo sprecando?", "risparmio", "al giorno"),
    ("che cosa guardo oggi?", "oggi", "Grecale"),
    ("quanto costa il carburante?", "prezzi", "VLSFO"),
    ("cos'è la turbosoffiante?", None, "turbina"),
    ("apri la pagina interventi", "navigazione", "Interventi"),
    ("che tempo fa a Genova?", None, "non mi occupo"),
    ("voto cii della Libeccio", None, "**E**"),
])
def test_domande(parla, domanda, scheda, parola):
    r = parla(domanda)
    assert parola in r["testo"], r["testo"]
    assert (tipi(r) == [scheda]) if scheda else not tipi(r)


def test_dal_problema_al_risparmio_e_ritorno(parla, db):
    parla("perché la Libeccio consuma tanto?")
    assert stati(parla("sì")) == [("crea_intervento", "eseguita")]
    assert stati(parla("entro fine mese")) == [("aggiorna_intervento", "eseguita")]
    i = db.query(models.Intervento).filter(models.Intervento.stato != "fatto").one()
    assert i.scadenza is not None
    r = parla("ho pulito il refrigerante della Libeccio")
    assert "conferma il risparmio" in r["testo"]
    assert db.query(models.Risparmio).filter_by(nave_id="libeccio").count() == 1
    assert stati(parla("annulla")) == [("aggiorna_intervento", "annullata")]
    assert db.query(models.Risparmio).filter_by(nave_id="libeccio").count() == 0
    assert db.query(models.Diagnosi).filter_by(nave_id="libeccio").one().stato != "risolta"


def test_la_regolazione_chiede_conferma(parla, db):
    parla("ottimizza la Scirocco")
    r = parla("sì")
    assert stati(r) == [("applica_regolazione", "in_attesa")]
    assert not db.get(models.Nave, "scirocco").motore.regolazioni
    assert stati(parla("sì")) == [("applica_regolazione", "confermata")]
    db.expire_all()
    assert db.get(models.Nave, "scirocco").motore.regolazioni
    assert "Tramontana" in parla("e la Tramontana?")["testo"]
    assert "al 50% di carico" in parla("e al 50%?")["testo"]


def test_un_no_non_fa_niente(parla, db):
    parla("elimina la nave Ostro")
    assert stati(parla("no")) == [("elimina_nave", "rifiutata")]
    assert db.get(models.Nave, "ostro") is not None


def test_eliminare_una_nave(parla, db):
    parla("elimina la nave Ostro")
    parla("sì")
    assert db.get(models.Nave, "ostro") is None and db.query(models.Misura).filter_by(nave_id="ostro").count() == 0


def test_misura_dubbia_non_si_ottimizza(parla):
    r = parla("ottimizza la Ponente")
    assert "non è affidabile" in r["testo"] and not r["azioni"] and not r["schede"]


def test_oltre_i_limiti_lo_dice(parla):
    assert "Non farlo" in parla("e se alzo la pressione massima della Tramontana di 12 bar?")["testo"]


def test_due_richieste_insieme(parla):
    r = parla("programma la pulizia della carena sulla Grecale entro marzo e scrivi alla nave")
    assert stati(r) == [("crea_intervento", "eseguita"), ("prepara_messaggio", "eseguita")]


def test_misura_dettata_con_pochi_valori(parla, db):
    parla("aggiungi una misura per la Ostro")
    parla("carico 70%, consumo 172, pressione massima 150, compressione 128")
    prima = {d.id for d in db.query(models.Diagnosi).filter_by(nave_id="ostro", stato="aperta")}
    r = parla("sì")
    assert stati(r) == [("aggiungi_misura", "confermata")]
    db.expire_all()
    aperte = {d.id: d.guasto for d in db.query(models.Diagnosi).filter_by(nave_id="ostro", stato="aperta")}
    assert prima <= set(aperte), "un problema non misurato non si chiude da solo"
    assert "refrigerante_acqua" not in aperte.values(), "senza i dati del refrigerante non lo si accusa"


def test_prezzo_nave_ricordi(parla, db):
    assert "700" in parla("metti il vlsfo a 700")["testo"]
    assert stati(parla("annulla")) == [("imposta_prezzo", "annullata")]
    parla("mi chiamo Enrico")
    assert "Enrico" in parla("ciao")["testo"]
    parla("aggiungi la nave Bora")
    assert stati(parla("12000")) == [("crea_nave", "in_attesa")]
    parla("sì")
    assert "nessuna misura" in parla("come sta la Bora?")["testo"]


def test_stessa_chiave_una_risposta(parla, db):
    a = parla("crea il rapporto della flotta", chiave="k1")
    b = parla("crea il rapporto della flotta", chiave="k1")
    assert a["id"] == b["id"] and db.query(models.Rapporto).count() == 1


def test_contesto_della_pagina(parla):
    from app.motore.contesto import ContestoPagina

    r = parla("perché consuma troppo?", contesto=ContestoPagina(pagina="nave", nave_id="libeccio"))
    assert "Libeccio" in r["testo"] and "refrigerante" in r["testo"]


def test_ogni_suggerimento_si_capisce(db):
    """I pulsanti sotto le risposte sono messaggi: nessuno deve finire in «non ho capito»."""
    visti, coda = set(), [(None, x) for x in ["Come va la flotta?", "Che problemi ha la Libeccio?", "Ottimizza la Tramontana", "Quali interventi ci sono?", "Come sta la Ponente?", "Quanto stiamo sprecando?", "Mostrami i cilindri della Ostro", "Cos'è lo SFOC?"]]
    while coda and len(visti) < 70:
        prima, t = coda.pop(0)
        if t in visti or t in ("Sì", "No", "Annulla", "Entro fine mese"):  # questi rispondono a una domanda precisa, provata sopra
            continue
        visti.add(t)
        chat = chats.crea(db, "utente_locale")["id"]
        chats.manda_messaggio(db, "utente_locale", chat, prima or "come sta la Libeccio?")
        r = chats.manda_messaggio(db, "utente_locale", chat, t)
        assert "Non ho capito" not in r["testo"], t
        coda += [(t, s) for s in r["seguiti"]]
    assert len(visti) > 30
