import os
import sqlite3

os.environ["OPENBLAS_NUM_THREADS"] = "1"  # le prove girano in parallelo
os.environ["PROVIDER_MODE"] = "locale"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["OSSERVA_CARTELLA"] = "false"

import pytest

from app import db as base
from app.dati import demo
from app.motore import chats, llm


@pytest.fixture(scope="session")
def _flotta():
    """La flotta dimostrativa si calcola una volta sola e poi si copia, un database nuovo per ogni prova."""
    base.usa_url("sqlite://")
    base.crea_tabelle()
    s = base.fabbrica_sessioni()()
    demo.carica(s)
    chats.utente_locale(s)
    copia = sqlite3.connect(":memory:", check_same_thread=False)
    base.motore().raw_connection().driver_connection.backup(copia)
    s.close()
    return copia


@pytest.fixture()
def db(_flotta):
    base.usa_url("sqlite://")
    _flotta.backup(base.motore().raw_connection().driver_connection)
    s = base.fabbrica_sessioni()()
    yield s
    s.close()
    llm.forza(None)


@pytest.fixture()
def client(db):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture()
def parla(db):
    """Una conversazione: `parla("ciao")` manda un messaggio e restituisce la risposta."""
    chat = chats.crea(db, "utente_locale")["id"]

    def f(testo, **k):
        r = chats.manda_messaggio(db, "utente_locale", chat, testo, **k)
        f.ultimo = r
        return r

    f.chat = chat
    return f
