import os
import sqlite3

os.environ["OPENBLAS_NUM_THREADS"] = "1"  # tests run in parallel
os.environ["PROVIDER_MODE"] = "local"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["WATCH_INBOX"] = "false"

import pytest

from app import db as database
from app.agent import chats, llm
from app.data import demo


@pytest.fixture(scope="session")
def _fleet():
    """The demo fleet is computed once and then copied, a new database for every test."""
    database.use_url("sqlite://")
    database.init_db()
    s = database.session_factory()()
    demo.set_defaults(s)
    demo.load(s)
    chats.local_user(s)
    s.commit()
    copy = sqlite3.connect(":memory:", check_same_thread=False)
    database.engine().raw_connection().driver_connection.backup(copy)
    s.close()
    return copy


@pytest.fixture()
def db(_fleet):
    database.use_url("sqlite://")
    _fleet.backup(database.engine().raw_connection().driver_connection)
    s = database.session_factory()()
    yield s
    s.close()
    llm.force(None)


@pytest.fixture()
def client(db):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture()
def talk(db):
    """A conversation: `talk("hello")` sends a message and returns the answer."""
    chat = chats.create(db, "utente_locale")["id"]

    def f(text, **k):
        r = chats.send_message(db, "utente_locale", chat, text, **k)
        f.last = r
        return r

    f.chat = chat
    return f
