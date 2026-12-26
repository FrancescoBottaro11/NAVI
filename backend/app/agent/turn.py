"""A turn is a single transaction (as in Toof's `turno.py`). Inside the turn services `flush`, they do not `commit`: the commit is
done by `chats.send_message` together with the message, and an exception undoes everything."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy.orm import Session

_in_turn: ContextVar[bool] = ContextVar("navi_in_turn", default=False)
_turn_id: ContextVar[str | None] = ContextVar("navi_turn_id", default=None)


@contextmanager
def turn_transaction(turn_id: str | None = None):
    """A nested block without an id (a confirmation inside the turn) keeps the turn's one."""
    token = _in_turn.set(True)
    token_id = _turn_id.set(turn_id) if turn_id is not None else None
    try:
        yield
    finally:
        if token_id is not None:
            _turn_id.reset(token_id)
        _in_turn.reset(token)


def current_turn() -> str | None:
    return _turn_id.get()


@contextmanager
def savepoint(db: Session):
    """If the block raises, only its writes are undone. With SQLite the transaction must be opened first, otherwise the
    savepoint RELEASE would commit and the turn could no longer be undone."""
    conn = db.connection()
    if conn.dialect.name == "sqlite" and not conn.connection.dbapi_connection.in_transaction:
        conn.exec_driver_sql("BEGIN")
    with db.begin_nested():
        yield


def save(db: Session) -> None:
    """Inside a turn `flush` (can be undone), outside `commit`."""
    if _in_turn.get():
        db.flush()
    else:
        db.commit()
