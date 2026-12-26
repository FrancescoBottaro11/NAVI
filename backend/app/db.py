"""Database: SQLite in locale, un file solo. Le date si salvano in UTC e tornano sempre con il fuso."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator

from app.config import CARTELLA_DATI, impostazioni


class Base(DeclarativeBase):
    pass


class DataOraUTC(TypeDecorator):
    """SQLite non conserva il fuso: si salva in UTC e si rilegge con il fuso UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Serve una data con il fuso orario.")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect):
        return None if value is None else value.replace(tzinfo=timezone.utc)


_motore = None
_fabbrica: sessionmaker[Session] | None = None


def _crea_motore(url: str):
    if url.startswith("sqlite"):
        in_memoria = ":memory:" in url or url == "sqlite://"
        opzioni: dict = {"connect_args": {"check_same_thread": False, "timeout": 15}}
        if in_memoria:
            opzioni["poolclass"] = StaticPool
        else:
            CARTELLA_DATI.mkdir(parents=True, exist_ok=True)
        motore = create_engine(url, **opzioni)

        @event.listens_for(motore, "connect")
        def _pragma(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            if not in_memoria:
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

        return motore
    return create_engine(url, pool_pre_ping=True)


def motore():
    global _motore, _fabbrica
    if _motore is None:
        _motore = _crea_motore(impostazioni().url_database)
        _fabbrica = sessionmaker(bind=_motore, autoflush=True, expire_on_commit=False)
    return _motore


def fabbrica_sessioni() -> sessionmaker[Session]:
    motore()
    assert _fabbrica is not None
    return _fabbrica


def usa_url(url: str) -> None:
    """Per i test: un database diverso, creato da zero."""
    global _motore, _fabbrica
    if _motore is not None:
        _motore.dispose()
    _motore = _crea_motore(url)
    _fabbrica = sessionmaker(bind=_motore, autoflush=True, expire_on_commit=False)


def crea_tabelle() -> None:
    from app import models  # noqa: F401 - registra le tabelle

    Base.metadata.create_all(motore())


def get_db() -> Generator[Session, None, None]:
    db = fabbrica_sessioni()()
    try:
        yield db
    finally:
        db.close()
