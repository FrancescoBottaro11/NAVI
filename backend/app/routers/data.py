"""Measurement files, reports, vessel messages, settings, glossary."""

from __future__ import annotations

import time
from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import clock, models
from app.agent.llm import get_llm, mode
from app.config import settings
from app.data.faults import CARDS
from app.data.glossary import ENTRIES
from app.db import get_db
from app.errors import ModelError
from app.errors import http_error
from app.physics import simulator
from app.services import importer, mutations, noon, views

from app.agent import chats
from app.physics.curves import ShopCurve
from app.physics import costs
router = APIRouter()


@router.get("/status")
def status(db: Session = Depends(get_db)):
    """For the interface: which brain we talk with, and whether a new file has arrived from the folder."""
    try:
        model, ready = get_llm().name, True
    except Exception:  # noqa: BLE001 - the key is missing: say so without blocking the pages
        model, ready = "", False
    f = db.query(models.ImportedFile).order_by(models.ImportedFile.created_at.desc()).first()
    u = db.get(models.User, models.LOCAL_USER)
    return {"mode": mode(), "model": model, "ready": ready, "name": u.name if u else "", "last_file": f.id if f else None, "inbox": str(settings().inbox),
            "to_confirm": db.query(models.Action).filter_by(status="pending").count()}


# ------------------------------------------------------------------------------------------------------------------- files


def _file(db: Session, f: models.ImportedFile) -> dict:
    x = f.content or {}
    v = importer.vessel_of(db, f) if x.get("measurements") or x.get("noon") else None
    return {"id": f.id, "file_name": f.file_name, "source": f.source, "status": f.status, "outcome": f.outcome, "created_at": f.created_at.isoformat(),
            "kind": x.get("kind", "engine"), "measurements": len(x.get("measurements", [])), "noon_reports": len(x.get("noon", [])), "columns": x.get("columns", []), "ignored": x.get("ignored", []), "notes": x.get("notes", []),
            "vessel_id": v.id if v else None, "vessel": v.name if v else None}


@router.get("/files")
def list_files(db: Session = Depends(get_db)):
    return [_file(db, f) for f in db.query(models.ImportedFile).order_by(models.ImportedFile.created_at.desc()).limit(30).all()]


@router.post("/files")
def upload(file: UploadFile = File(...), chat_id: str | None = Form(default=None), db: Session = Depends(get_db)):
    data = file.file.read(importer.MAX_BYTES + 1)
    if len(data) > importer.MAX_BYTES:
        raise http_error(413, "too_large", "The file is too large: 5 MB at most.")
    f = importer.save_file(db, file.filename or "file", data, source="chat" if chat_id else "page", chat_id=chat_id)
    db.commit()
    return _file(db, f)


class ImportRequest(BaseModel):
    vessel_id: str
    shop_test: bool = False


@router.post("/files/{file_id}/import")
def import_file(file_id: str, d: ImportRequest, db: Session = Depends(get_db)):
    f = db.get(models.ImportedFile, file_id)
    if f is None:
        raise http_error(404, "not_found", "This file no longer exists.")
    v = mutations.vessel_or_404(db, d.vessel_id)
    if d.shop_test:
        loads = importer.replace_shop_test(db, v, f.content)
        f.status, f.outcome = "imported", f"Shop test of {v.name} updated: {loads} loads"
    else:
        importer.import_file(db, f, v)
    db.commit()
    return _file(db, f)


@router.delete("/files/{file_id}", status_code=204)
def discard(file_id: str, db: Session = Depends(get_db)):
    f = db.get(models.ImportedFile, file_id)
    if f is not None and f.status != "imported":
        f.status = "discarded"
        db.commit()


def _csv(text: str, name: str) -> Response:
    return Response("\ufeff" + text, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/template.csv")
def template():
    return _csv(importer.TEMPLATE_CSV, "navi-measurement-template.csv")


@router.get("/sample.csv")
def sample(vessel_id: str = "tramontana", db: Session = Depends(get_db)):
    """A file as the vessel would send it, to try the import. Demo vessels only."""
    v = mutations.vessel_or_404(db, vessel_id)
    if not v.is_demo:
        raise http_error(409, "real_vessel", "Sample files are created only for demo vessels.")
    last = views.latest_measurement(db, v.id)
    amb = {k: last.values[k] for k in ("t_air", "t_water", "p_ambient", "lcv") if last.values.get(k) is not None}
    now = clock.now_utc()
    values, cylinders = simulator.measure(v.engine, last.load, v.engine.adjustments, amb, now.minute + now.hour * 60 + 9000)
    rows = [{"at": max(now - timedelta(minutes=2), last.taken_at), "load": last.load, "values": values, "cylinders": cylinders}]
    return _csv(importer.to_csv(v, rows), f"sample-measurement-{v.id}.csv")


# -------------------------------------------------------------------------------------------------------- reports and messages


class NewReport(BaseModel):
    vessel_id: str | None = None


@router.get("/reports")
def reports(db: Session = Depends(get_db)):
    R = models.Report
    return [{"id": r.id, "title": r.title, "kind": r.kind, "vessel_id": r.vessel_id, "created_at": r.created_at.isoformat()} for r in db.query(R).order_by(R.created_at.desc()).limit(100).all()]


@router.post("/reports")
def create_report(d: NewReport, db: Session = Depends(get_db)):
    r = mutations.create_report(db, mutations.vessel_or_404(db, d.vessel_id) if d.vessel_id else None)
    db.commit()
    return {"id": r.id, "title": r.title}


def _report_or_404(db: Session, report_id: str) -> models.Report:
    r = db.get(models.Report, report_id)
    if r is None:
        raise http_error(404, "not_found", "This report no longer exists.")
    return r


@router.get("/reports/{report_id}")
def report(report_id: str, db: Session = Depends(get_db)):
    r = _report_or_404(db, report_id)
    return {"id": r.id, "title": r.title, "kind": r.kind, "vessel_id": r.vessel_id, "created_at": r.created_at.isoformat(), "content": r.content}


@router.delete("/reports/{report_id}", status_code=204)
def delete_report(report_id: str, db: Session = Depends(get_db)):
    r = db.get(models.Report, report_id)
    if r is not None:
        db.delete(r)
        db.commit()


class NewVesselMessage(BaseModel):
    vessel_id: str
    diagnosis_id: str | None = None
    optimization_id: str | None = None
    text: str = Field(default="", max_length=4000)


def _message(db: Session, m: models.VesselMessage) -> dict:
    v = db.get(models.Vessel, m.vessel_id)
    return {"id": m.id, "vessel_id": v.id, "vessel": v.name, "recipient": v.chief_engineer, "subject": m.subject, "text": m.body, "status": m.status,
            "created_at": m.created_at.isoformat(), "sent_at": m.sent_at.isoformat() if m.sent_at else None}


@router.get("/messages")
def messages(vessel_id: str | None = None, db: Session = Depends(get_db)):
    q = db.query(models.VesselMessage)
    q = q.filter_by(vessel_id=vessel_id) if vessel_id else q
    return [_message(db, m) for m in q.order_by(models.VesselMessage.created_at.desc()).limit(50)]


@router.patch("/messages/{message_id}")
def mark_message(message_id: str, d: dict, db: Session = Depends(get_db)):
    m = db.get(models.VesselMessage, message_id)
    if m is None:
        raise http_error(404, "not_found", "This message no longer exists.")
    if d.get("status") not in ("draft", "sent"):
        raise http_error(422, "status", "A message is a draft or sent.")
    m.status, m.sent_at = d["status"], clock.now_utc() if d["status"] == "sent" else None
    db.commit()
    return _message(db, m)


@router.get("/noon-template.csv")
def noon_template():
    return _csv(noon.HEADER + "\n", "navi-noon-template.csv")


@router.get("/sample-shop-test.csv")
def shop_test_sample(vessel_id: str = "tramontana", db: Session = Depends(get_db)):
    """The new-engine test at three loads, in the measurement format, to try replacing it. Demo vessels only."""
    v = mutations.vessel_or_404(db, vessel_id)
    if not v.is_demo:
        raise http_error(409, "real_vessel", "Sample files are created only for demo vessels.")
    curve, engine, rows = ShopCurve(v.engine.shop_test), v.engine, []
    for load in (0.5, 0.75, 1.0):
        at = curve.all(load)
        values = {**at, "power_kw": load * engine.mcr_kw, "fuel_kg_h": at["sfoc"] * load * engine.mcr_kw / 1000, "lcv": 42_700, "t_air": 25.0, "t_water": 25.0, "p_ambient": 1000.0}
        rows.append({"at": clock.now_utc() - timedelta(hours=len(rows)), "load": load, "values": values, "cylinders": [{k: at.get(k) for k in ("pmax", "pcomp", "t_exh")} for _ in range(engine.cylinders)]})
    return _csv(importer.to_csv(v, rows), f"sample-shop-test-{v.id}.csv")


@router.get("/sample-noon.csv")
def noon_sample(vessel_id: str = "grecale", db: Session = Depends(get_db)):
    return _csv(noon.sample(mutations.vessel_or_404(db, vessel_id)), "noon-sample.csv")


@router.post("/messages")
def message(d: NewVesselMessage, db: Session = Depends(get_db)):
    v = mutations.vessel_or_404(db, d.vessel_id)
    dia = db.get(models.Diagnosis, d.diagnosis_id) if d.diagnosis_id else None
    opt = db.get(models.Optimization, d.optimization_id) if d.optimization_id else None
    if any(x is not None and x.vessel_id != v.id for x in (dia, opt)):
        raise http_error(409, "other_vessel", "The chosen problem belongs to another vessel.")
    m = mutations.draft_message(db, v, diagnosis=dia, optimization_run=opt, text=d.text)
    db.commit()
    return {"id": m.id, "vessel": v.name, "recipient": v.chief_engineer, "subject": m.subject, "text": m.body}


# ---------------------------------------------------------------------------------------------------------------- settings


@router.get("/settings")
def read_settings(db: Session = Depends(get_db)):
    p = views.prices(db)
    u = db.get(models.User, models.LOCAL_USER)
    return {"items": [{"key": k, "name": n, "unit": un, "value": p[k], "min": lo, "max": hi} for k, (n, un, lo, hi) in mutations.PRICE_SETTINGS.items()],
            "price_date": p["price_date"], "name": u.name if u else ""}


class SettingChange(BaseModel):
    key: str
    value: float


@router.post("/settings/test-llm")
def test_llm():
    """One small request to the chosen model, only when the person asks. Keys and provider messages are never returned."""
    current = mode()
    if current == "local":
        return {"ok": True, "mode": "local", "model": "local brain", "actual_model": "local brain", "latency_ms": 0, "error_code": None, "message": "The local brain needs no connection."}
    start = time.monotonic()
    model = settings().openai_model if current == "openai" else settings().anthropic_model
    try:
        actual = get_llm().ping()
    except ModelError as exc:
        return {"ok": False, "mode": current, "model": model, "actual_model": None, "latency_ms": int((time.monotonic() - start) * 1000), "error_code": exc.code, "message": exc.message}
    ms = int((time.monotonic() - start) * 1000)
    return {"ok": True, "mode": current, "model": model, "actual_model": actual, "latency_ms": ms, "error_code": None, "message": f"Connected to {actual} in {ms} ms."}


@router.patch("/settings")
def change_settings(d: SettingChange, db: Session = Depends(get_db)):
    mutations.set_price(db, d.key, d.value)
    db.commit()
    return read_settings(db)


class UserName(BaseModel):
    name: str = Field(max_length=80)


@router.put("/user")
def change_name(d: UserName, db: Session = Depends(get_db)):
    from app.agent import chats

    chats.local_user(db).name = d.name.strip()
    db.commit()
    return {"name": d.name.strip()}


class DemoReset(BaseModel):
    include_chats_and_prices: bool = True


@router.post("/demo/reset")
def reset_demo(d: DemoReset | None = None, db: Session = Depends(get_db)):
    """Put the eight demo vessels back as on day one. Real vessels and their data are not touched."""
    from app.data import demo

    for v in db.query(models.Vessel).filter_by(is_demo=True).all():
        mutations.delete_vessel(db, v)
    db.flush()
    names = {v.name.casefold() for v in db.query(models.Vessel).all()}
    if any(x in names for x in demo.NAMES):
        raise http_error(409, "duplicate", "One of your vessels has the same name as a demo vessel: rename it first.")
    if (d or DemoReset()).include_chats_and_prices:
        # Fleet reports mix demo and real vessels and can be written again; prices go back to the published defaults
        db.query(models.Report).filter(models.Report.vessel_id.is_(None)).delete(synchronize_session=False)
        db.query(models.Setting).filter(models.Setting.key.in_([*costs.DEFAULTS])).delete(synchronize_session=False)
        chats.local_user(db)
        chats.clear(db, models.LOCAL_USER, chats.main_chat(db, models.LOCAL_USER).id)
    demo.load(db, beside_real=True)
    db.commit()
    return {"vessels": db.query(models.Vessel).count()}


@router.get("/glossary")
def glossary():
    return {"entries": [{k: v[k] for k in ("id", "title", "text")} for v in ENTRIES],
            "faults": [{"id": s.code, "title": s.name, "plain": s.plain, "why": s.why_fuel, "check": s.check, "remedy": s.remedy} for s in CARDS.values()]}
