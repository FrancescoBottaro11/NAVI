"""Tables. First the domain (vessels, engines, measurements…), then the conversation engine (chats, actions, memories, trace)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UTCDateTime

# The single local person. The value predates the English migration and is kept so existing ids do not change.
LOCAL_USER = "utente_locale"


def _vessel_fk(**kw):
    return mapped_column(String(64), ForeignKey("vessels.id", ondelete="CASCADE"), **kw)


class SchemaVersion(Base):
    """1 = legacy Italian schema, 2 = English schema, 3 = total vessel fuel in noon reports."""

    __tablename__ = "schema_version"

    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    applied_at: Mapped[str] = mapped_column(String(40), nullable=False)


# ------------------------------------------------------------------------------------------------------------------ domain


class Vessel(Base):
    __tablename__ = "vessels"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)  # constants.VESSEL_TYPES
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dwt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Route and position for the chart: [[lon, lat], …]; `progress` 0-1 along the route
    route_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    route: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    speed_knots: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="at_sea")
    fuel: Mapped[str] = mapped_column(String(16), nullable=False, default="VLSFO")
    sea_days_per_year: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    # Share of emissions that pays the EU CO2 price (0-1)
    eu_share: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    chief_engineer: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)

    engine: Mapped[Engine | None] = relationship(back_populates="vessel", uselist=False, cascade="all, delete-orphan")


class Engine(Base):
    """The vessel's main engine, with its shop test (the engine when new) and its limits."""

    __tablename__ = "engines"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vessel_id: Mapped[str] = _vessel_fk(nullable=False, unique=True)
    maker: Mapped[str] = mapped_column(String(48), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    cylinders: Mapped[int] = mapped_column(Integer, nullable=False)
    bore_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    stroke_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    mcr_kw: Mapped[float] = mapped_column(Float, nullable=False)
    mcr_rpm: Mapped[float] = mapped_column(Float, nullable=False)
    control: Mapped[str] = mapped_column(String(16), nullable=False, default="electronic")  # electronic | camshaft
    tc_model: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    tc_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    firing_order: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # [{load, power_kw, rpm, sfoc, pmax, pcomp, pscav, t_exh, …}] at ISO conditions
    shop_test: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    limits: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Measurements older than this belong to the engine as it was before a repair or a new shop test
    baseline_epoch_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Settings in use now, as offsets from the shop test settings
    adjustments: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Demo engines only: how the simulated engine really is (faults, coefficients). Never shown, never given to the model.
    simulation: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    vessel: Mapped[Vessel] = relationship(back_populates="engine")


class Measurement(Base):
    """A performance check: values read on board at one moment, at a steady load."""

    __tablename__ = "measurements"
    __table_args__ = (Index("ix_measurements_vessel_taken", "vessel_id", "taken_at"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vessel_id: Mapped[str] = _vessel_fk(nullable=False)
    taken_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="file")  # file | manual | demo | test
    file_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    load: Mapped[float] = mapped_column(Float, nullable=False)  # fraction of maximum power
    values: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cylinders: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # Analysis results: ISO-corrected, expected, deviations, quality, excess
    analysis: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    adjustments: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # in use when the measurement was taken
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # against double imports
    flagged_unreliable: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=False)  # set by a person
    flag_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class NoonReport(Base):
    __tablename__ = "noon_reports"
    __table_args__ = (Index("ux_noon_vessel_day", "vessel_id", "day", unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vessel_id: Mapped[str] = _vessel_fk(nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    sea_hours: Mapped[float] = mapped_column(Float, nullable=False, default=24.0)
    miles: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    speed: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    load: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    consumption_t: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)  # main engine
    total_fuel_t: Mapped[float | None] = mapped_column(Float, nullable=True)  # whole vessel, when the noon report gives it
    excess_t: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)  # tonnes above the new engine
    wind_beaufort: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slip_pct: Mapped[float | None] = mapped_column(Float, nullable=True)  # hull speed loss, %
    draft_m: Mapped[float | None] = mapped_column(Float, nullable=True)


class Diagnosis(Base):
    """A cause that was found: what, how confident the model is, what it costs."""

    __tablename__ = "diagnoses"
    __table_args__ = (Index("ix_diagnoses_vessel_status", "vessel_id", "status"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vessel_id: Mapped[str] = _vessel_fk(nullable=False)
    measurement_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fault: Mapped[str] = mapped_column(String(48), nullable=False)  # card code in data/faults.py
    cylinder: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)  # 0-1
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")  # high | medium | low
    cost_g_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    intensity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # what pointed to it
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")  # constants.DIAGNOSIS_STATES
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    opened_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Intervention(Base):
    __tablename__ = "interventions"
    __table_args__ = (Index("ix_interventions_vessel_status", "vessel_id", "status"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vessel_id: Mapped[str] = _vessel_fk(nullable=False)
    diagnosis_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    priority: Mapped[str] = mapped_column(String(8), nullable=False, default="medium")
    location: Mapped[str] = mapped_column(String(24), nullable=False, default="at_sea")
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="todo")
    saving_usd_day: Mapped[float | None] = mapped_column(Float, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Optimization(Base):
    """A search for better settings, with all its trials, constraints and the final advice."""

    __tablename__ = "optimizations"
    __table_args__ = (Index("ix_optimizations_vessel", "vessel_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vessel_id: Mapped[str] = _vessel_fk(nullable=False)
    measurement_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    load: Mapped[float] = mapped_column(Float, nullable=False)
    baseline: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    recommended: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    trials: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    constraints: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    chart: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # grid for the engine chart
    saving_g_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    uncertainty_g_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # calculated | proposed | applied | verified | discarded
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="calculated")
    verification_measurement_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verified_saving_g_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Saving(Base):
    """Verified savings only: an entry exists once a later measurement confirmed it."""

    __tablename__ = "savings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vessel_id: Mapped[str] = _vessel_fk(nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # adjustment | intervention
    source_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    g_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    t_day: Mapped[float] = mapped_column(Float, nullable=False)
    since: Mapped[date] = mapped_column(Date, nullable=False)
    confidence_status: Mapped[str | None] = mapped_column(String(16), nullable=True)  # confirmed | provisional
    ci_95_g_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    n_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    n_after: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vessel_id: Mapped[str | None] = _vessel_fk(nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # vessel | fleet
    content: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class VesselMessage(Base):
    """A message ready for the vessel. NAVI sends nothing: copy it or open it in your own mail."""

    __tablename__ = "vessel_messages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vessel_id: Mapped[str] = _vessel_fk(nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")  # draft | sent
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Setting(Base):
    """Prices, CO2 cost and other NAVI settings (key, value)."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # {"v": …}
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class ImportedFile(Base):
    """Every file read and how it went, so the same measurement does not enter twice."""

    __tablename__ = "imported_files"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="page")  # page | chat | inbox
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    content: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # rows read and columns recognised
    # read | imported | error | discarded
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="read")
    outcome: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    measurements: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # ids of the measurements created
    chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


# ------------------------------------------------------------------------------------------------------------ conversation


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    is_main: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    user_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    # Conversation state, written ONLY by the server (vessel under discussion, recent items, open offer)
    state: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # "Clear chat" increments it: a turn that ends with a different value saves nothing
    clear_epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    messages: Mapped[list[Message]] = relationship(back_populates="chat", cascade="all, delete-orphan", order_by="(Message.created_at, Message.position)")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), ForeignKey("chats.id", ondelete="CASCADE"), nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | navi
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    sources: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # where the data in the answer comes from
    cards: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # charts and tables, prepared by the server
    actions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    followups: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # ready-made next sentences
    attachments: Mapped[list | None] = mapped_column(JSON, nullable=True)
    from_page: Mapped[str | None] = mapped_column(String(160), nullable=True)

    chat: Mapped[Chat] = relationship(back_populates="messages")


class Turn(Base):
    """One row per turn: metadata only (never text), to understand why a turn went wrong."""

    __tablename__ = "turns"
    __table_args__ = (Index("ux_turns_chat_key", "chat_id", "idempotency_key", unique=True),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_message_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    navi_message_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    model_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tools: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # [{name, duration_ms, outcome, error}]
    actions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")  # ok | provider | tool_failed | error
    error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)


class Action(Base):
    """Action ledger: one row per action executed (with Undo) or waiting for confirmation, and per failed attempt."""

    __tablename__ = "actions"
    __table_args__ = (Index("ix_actions_chat_status", "chat_id", "status"), Index("ix_actions_chat_key", "chat_id", "operation_key"))

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    turn_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # only what is needed to run or undo it
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # constants.ACTION_STATES
    ref_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vessel_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    label: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    details: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # rows on the card: [{name, value}]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # end of Undo or confirmation window
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(16), nullable=True)  # button | text | system
    result_code: Mapped[str | None] = mapped_column(String(24), nullable=True)  # constants.RESULT_CODES
    result_detail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    operation_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    superseded_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Memory(Base):
    """Long-term memory: created only on explicit request ("remember that…")."""

    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    vessel_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class Preference(Base):
    __tablename__ = "preferences"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
