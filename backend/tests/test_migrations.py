"""Upgrading a populated database of the Italian version: nothing is lost and it keeps working."""

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from app import clock, migrations, models
from app import db as database
from app.agent import actions, chats

FIXTURE = Path(__file__).parent / "fixtures" / "v1_italian.sql"
TABLES = {
    "utenti": "users", "navi": "vessels", "motori": "engines", "misure": "measurements", "rapporti_giornalieri": "noon_reports", "diagnosi": "diagnoses",
    "interventi": "interventions", "ottimizzazioni": "optimizations", "risparmi": "savings", "rapporti": "reports", "messaggi_bordo": "vessel_messages",
    "impostazioni": "settings", "file_importati": "imported_files", "chat": "chats", "messaggi": "messages", "turni": "turns", "azioni": "actions",
    "ricordi": "memories", "preferenze": "preferences",
}


def counts(path, names):
    c = sqlite3.connect(path)
    try:
        return [c.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names]
    finally:
        c.close()


@pytest.fixture()
def legacy(tmp_path):
    path = tmp_path / "navi.db"
    c = sqlite3.connect(path)
    c.executescript(FIXTURE.read_text(encoding="utf-8"))
    c.close()
    return path


def test_upgrade_keeps_everything(legacy):
    before = counts(legacy, TABLES)
    assert all(before), dict(zip(TABLES, before))  # the fixture has something in every table

    backup = migrations.migrate(legacy)

    assert backup and backup.is_file() and counts(backup, TABLES) == before
    assert counts(legacy, TABLES.values()) == before
    c = sqlite3.connect(legacy)
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    assert not set(TABLES) & {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}, "no old table is left"
    assert c.execute("SELECT version FROM schema_version").fetchall() == [(migrations.VERSION,)]
    c.close()
    assert migrations.migrate(legacy) is None, "a second run does nothing"


def test_upgraded_data_is_usable(legacy):
    database.use_url(f"sqlite:///{legacy}")
    database.init_db()
    s = database.session_factory()()
    try:
        names = {v.name: v for v in s.query(models.Vessel)}
        assert "Bora" in names and not names["Bora"].is_demo and names["Libeccio"].is_demo
        assert s.query(models.Measurement).filter_by(vessel_id=names["Bora"].id).one().values["sfoc"] == pytest.approx(171.4)
        assert s.query(models.Diagnosis).filter_by(vessel_id="libeccio").one().fault == "fouled_air_cooler"
        assert {a.status for a in s.query(models.Action)} == {"executed", "pending"}
        assert "user_name" in {m.key for m in s.query(models.Memory)}

        from app.services import views

        for v in names.values():
            views.detail(s, v)
        views.fleet(s)
        for chat in s.query(models.Chat):
            chats.detail(s, chat.user_id, chat.id)

        # The fixture's timestamps are fixed: keep its pending action from expiring as time passes
        s.query(models.Action).filter_by(status="pending").update({"expires_at": clock.now_utc() + timedelta(hours=1)})
        pending = s.query(models.Action).filter_by(status="pending").one()
        assert pending.kind == "delete_vessel"
        assert actions.confirm(s, pending.id, pending.user_id).status == "confirmed"
        s.expire_all()
        assert s.get(models.Vessel, "ostro") is None
        price = s.query(models.Action).filter_by(kind="set_price").one()
        assert actions.undo(s, price.id, price.user_id).status == "undone"
        intervention = s.query(models.Action).filter_by(kind="create_intervention").one()
        assert actions.undo(s, intervention.id, intervention.user_id).status == "undone"
    finally:
        s.close()


def test_a_failed_upgrade_changes_nothing(legacy):
    c = sqlite3.connect(legacy)
    c.execute("ALTER TABLE navi ADD COLUMN sconosciuta TEXT")
    c.commit()
    c.close()
    before = legacy.read_bytes()
    with pytest.raises(migrations.MigrationError, match="nothing was changed"):
        migrations.migrate(legacy)
    assert legacy.read_bytes() == before
