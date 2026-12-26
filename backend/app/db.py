"""Database: SQLite locally, a single file. Datetimes are stored in UTC and always come back with their timezone."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator

from app.config import DATA_DIR, settings


class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator):
    """SQLite does not keep the timezone: store UTC and read it back as UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("A timezone-aware datetime is required.")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect):
        return None if value is None else value.replace(tzinfo=timezone.utc)


_engine = None
_factory: sessionmaker[Session] | None = None


def _create(url: str):
    if url.startswith("sqlite"):
        in_memory = ":memory:" in url or url == "sqlite://"
        options: dict = {"connect_args": {"check_same_thread": False, "timeout": 15}}
        if in_memory:
            options["poolclass"] = StaticPool
        else:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, **options)

        @event.listens_for(engine, "connect")
        def _pragma(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            if not in_memory:
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

        return engine
    return create_engine(url, pool_pre_ping=True)


def engine():
    global _engine, _factory
    if _engine is None:
        _engine = _create(settings().db_url)
        _factory = sessionmaker(bind=_engine, autoflush=True, expire_on_commit=False)
    return _engine


def session_factory() -> sessionmaker[Session]:
    engine()
    assert _factory is not None
    return _factory


def use_url(url: str) -> None:
    """For tests: a different database, created from scratch."""
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = _create(url)
    _factory = sessionmaker(bind=_engine, autoflush=True, expire_on_commit=False)


def sqlite_path() -> str | None:
    url = make_url(str(engine().url))
    return url.database if url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:") else None


def init_db() -> None:
    """Upgrade a legacy Italian database if there is one, then create whatever is missing."""
    from app import migrations, models  # noqa: F401 - registers the tables

    if path := sqlite_path():
        migrations.migrate(path)
        migrations.upgrade(path)
    Base.metadata.create_all(engine())
    migrations.stamp(engine())


def get_db() -> Generator[Session, None, None]:
    db = session_factory()()
    try:
        yield db
    finally:
        db.close()
