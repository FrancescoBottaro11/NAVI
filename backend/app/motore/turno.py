"""Un turno è una sola transazione (come `turno.py` di Toof). Dentro il turno i servizi fanno `flush`, non `commit`: il commit lo fa
`chats.manda_messaggio` insieme al messaggio, e un'eccezione annulla tutto."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy.orm import Session

_in_turno: ContextVar[bool] = ContextVar("navi_in_turno", default=False)
_turno_id: ContextVar[str | None] = ContextVar("navi_turno_id", default=None)


@contextmanager
def transazione_turno(turno_id: str | None = None):
    """Un blocco annidato senza id (una conferma dentro il turno) tiene quello del turno."""
    token = _in_turno.set(True)
    token_id = _turno_id.set(turno_id) if turno_id is not None else None
    try:
        yield
    finally:
        if token_id is not None:
            _turno_id.reset(token_id)
        _in_turno.reset(token)


def turno_corrente() -> str | None:
    return _turno_id.get()


@contextmanager
def savepoint(db: Session):
    """Se il blocco solleva un'eccezione si annullano solo le sue scritture. Con SQLite la transazione va aperta prima, altrimenti il
    RELEASE del savepoint farebbe commit e il turno non si potrebbe più annullare."""
    conn = db.connection()
    if conn.dialect.name == "sqlite" and not conn.connection.dbapi_connection.in_transaction:
        conn.exec_driver_sql("BEGIN")
    with db.begin_nested():
        yield


def salva(db: Session) -> None:
    """Dentro un turno `flush` (annullabile), fuori `commit`."""
    if _in_turno.get():
        db.flush()
    else:
        db.commit()
