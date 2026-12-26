"""Reads measurement files (CSV or Excel) as they are made on board: different column names, units, tables by rows or by columns.

Column names are recognised in English and Italian, numbers with a decimal point or comma, dates as yyyy-mm-dd or dd/mm/yyyy.
It does not guess in silence: it says which columns it understood, which it did not, and which values it converted. Nothing
enters without a confirmation.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date, datetime, time, timezone

from sqlalchemy.orm import Session

from app import clock, models
from app.errors import http_error, http_message
from app.physics import iso
from app.physics.curves import ShopCurve
from app.services import analysis, noon

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000

# quantity → patterns on the cleaned column name (English and Italian). Order matters: the most specific first.
_RULES: list[tuple[str, str]] = [
    ("dp_cooler", r"(dp|delta p|press\w* drop|caduta|perdita).*(cooler|sac\b|ac\b|refriger|scambiat)|pd air ic|dp_?refrigerante"),
    ("dp_filter", r"(dp|delta p|press\w* drop|caduta|perdita).*(filt|af\b)|suction press|pd air comp filter|dp_?filtro"),
    ("backpressure", r"contropress|back ?press|exh\w* gas press.*tc out|pr exh turb out"),
    ("dt_cooler", r"dt_?refrigerante|scarto aria acqua|dt_? ?cooler|air water difference"),
    ("p_ambient", r"barom|ambient press|pressione (esterna|ambiente|atmosferica)|pr baro|bar pressure|p_?ambiente"),
    ("t_water", r"(cool\w* water|acqua|c\.?w\.?|sea water|sw).*(sac|a/?c|cooler|inlet|\bin\b|refriger|mare)|te cw ic in|t_?acqua"),
    ("t_air", r"(blower|compr\w*|t/?c|turbo\w*) ?(intake|in\b|inlet).*(air|temp)|intake air|te air comp in|aria aspir|engine room temp|sala macchine|air temp.*compr|t_?aria\b"),
    ("t_scav", r"scav\w*.*temp|te air scav|temp.*lavaggio|t_?lavaggio"),
    ("pscav", r"scav\w*.*press|scav air (common )?p\b|p ?scav|pr air scav|scavenge press|pressione.*lavaggio|charge air press|boost"),
    ("t_before_tc", r"(before|prima).*(t/?c|turb)|(t/?c|turb\w*).*(inlet|\bin\b)|te exh turb in|t_?prima_?turbina"),
    ("t_after_tc", r"(after|dopo).*(t/?c|turb)|(t/?c|turb\w*).*(outlet|\bout\b)|te exh turb out|t_?dopo_?turbina"),
    ("tc_speed", r"(t/?c|turbo\w*).*(speed|rev|rpm|giri)|giri.*turb|fr tc"),
    ("t_exh", r"exh\w*.*temp|cyl exh gas|te exh cyl|temp.*scaric|scarico.*temp|t_?scarico"),
    ("pcomp", r"p ?comp|compression p|pressione.*compress|pr cyl comp"),
    ("pmax", r"p ?max|firing press|maximum combustion|combuti?o?n? p|peak press|pressione massima|pr cyl max"),
    ("fuel_index", r"fuel (index|pump index|command|rack)|governor index|indice"),
    ("sfoc", r"sfoc|specific fo|consumo specifico|bsfc|spec\w* fuel"),
    ("consumption", r"\bfoc\b|fo consumption|absolute consumption|consumo|fuel cons|me hfo"),
    ("lcv", r"\blcv\b|\blhv\b|cv fuel|potere calor|calorific|\bpci\b"),
    ("power_kw", r"output|shaft (power|hp)|effective power|power|potenza"),
    ("load", r"\bload\b|\bmcr\b|carico"),
    ("rpm", r"(engine|shaft|me) ?(speed|rpm)|speed.*(rpm|r/min|min)|\bn ?me\b|giri|\brpm\b"),
    ("vessel", r"vessel|ship|\bnave\b"),
    ("date", r"date|data\b|datetime|time ?stamp|quando"),
    ("hour", r"^(ora|time|utc|hour)$"),
]
_COMPILED = [(k, re.compile(r)) for k, r in _RULES]
_CYLINDER = re.compile(r"(?:cyl(?:inder)?|cil(?:indro)?|no|n|unit)?[\s._#-]*(\d{1,2})$")
PER_CYLINDER = ("pmax", "pcomp", "t_exh")
_SETTING_COLUMNS = {"pmax offset": "pmax", "pcomp/pscav offset": "compression_ratio", "exhaust valve open": "exhaust_open", "vit": "vit",
                    "injection begin offset": "injection_timing", "exhaust valve closing offset": "exhaust_close"}


def _clean(name: str) -> tuple[str, str]:
    """(cleaned name, unit in brackets)"""
    t = " ".join(str(name).replace("_", " ").lower().split())
    m = re.search(r"[\[(]([^\])]*)[\])]\s*$", t)
    unit = m.group(1).strip() if m and not re.fullmatch(r"(no\.?|cyl\w*|n)?[\s.-]*\d+", m.group(1).strip()) else ""
    t = re.sub(r"[\[(].*?[\])]", lambda x: " " if x.group(0)[1:-1].strip() == unit else " " + x.group(0)[1:-1], t)
    return re.sub(r"\s+", " ", re.sub(r"[^\w/.\s-]", " ", t)).strip(" .-"), unit


def _recognise(name: str) -> dict | None:
    t, unit = _clean(name)
    for phrase, lever in _SETTING_COLUMNS.items():
        if phrase in t and "offset" in t or t == phrase:
            return {"key": "setting", "lever": lever, "cylinder": None, "unit": unit}
    cyl = None
    m = _CYLINDER.search(t)
    base = t[: m.start()].strip(" .-_") if m and m.start() > 0 else t
    for k, rx in _COMPILED:
        if rx.search(t) or rx.search(base):
            if m and m.start() > 0 and k in PER_CYLINDER:
                cyl = int(m.group(1))
            return {"key": k, "cylinder": cyl, "unit": unit}
    return None


def _number(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    t = re.sub(r"[^\d,.\-+eE]", "", str(v)).strip()
    if not re.search(r"\d", t):
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", "") if re.fullmatch(r"[-+]?\d{1,3}(,\d{3})+", t) and len(t) > 5 else t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


_DATE_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y",
                 "%d-%m-%Y %H:%M", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%B %d, %Y", "%b %d, %Y")


def _when(v, hour=None) -> datetime | None:
    if isinstance(v, datetime):
        d = v
    elif isinstance(v, date):
        d = datetime.combine(v, time(12))
    else:
        t, d = str(v or "").strip(), None
        for f in _DATE_FORMATS:
            try:
                d = datetime.strptime(t.replace("Z", ""), f)
                break
            except ValueError:
                continue
        if d is None:
            return None
        if d.hour == 0 and d.minute == 0:
            m = re.match(r"(\d{1,2}):(\d{2})", str(hour or ""))
            d = d.replace(hour=int(m[1]), minute=int(m[2])) if m else d.replace(hour=12)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _convert(k: str, v: float, unit: str, notes: set[str]) -> float:
    """Everything in NAVI's units: bar absolute, °C, mmH₂O, kW, kg/h."""
    u = unit.replace(" ", "").replace("²", "2")
    if k in ("pmax", "pcomp", "pscav"):
        if u.startswith("mpa") or (not u and k != "pscav" and v < 30) or (not u and k == "pscav" and v < 0.6):
            v *= 10
            notes.add("pressures converted from MPa to bar")
        elif u in ("kg/cm2", "kgf/cm2", "kg/cm"):
            v *= 0.980665
            notes.add("pressures converted from kg/cm² to bar")
        elif u == "kpa":
            v /= 100
            notes.add("pressures converted from kPa to bar")
        elif u == "psi":
            v *= 0.0689476
            notes.add("pressures converted from psi to bar")
        if u in ("barg", "bar(g)"):
            v += 1.013
    elif k in ("dp_cooler", "dp_filter", "backpressure"):
        if u in ("mbar", "hpa"):
            v *= 10.2
            notes.add("pressure drops converted from mbar to mmH₂O")
        elif u == "bar":
            v *= 10_197
        elif u == "kpa":
            v *= 102
    elif k == "p_ambient":
        if u == "bar" or v < 2:
            v *= 1000
        elif u == "mmhg" or 700 <= v <= 800:
            v *= 1.33322
    elif k.startswith("t_") and u in ("f", "°f"):
        v = (v - 32) / 1.8
        notes.add("temperatures converted from °F to °C")
    elif k == "load" and v > 1.5:
        v /= 100
    elif k == "power_kw":
        if u == "mw" or v < 100 and not u:
            v *= 1000
        elif u in ("hp", "bhp", "ps"):
            v *= 0.7355
            notes.add("power converted from horsepower to kW")
    elif k == "consumption":
        v *= {"t/h": 1000, "mt/h": 1000, "t/day": 1000 / 24, "t/giorno": 1000 / 24, "mt": 1000 / 24, "mt/day": 1000 / 24, "t/d": 1000 / 24, "t/24h": 1000 / 24}.get(u, 1)
    elif k == "lcv" and v < 100:
        v *= 1000
    return v


# ----------------------------------------------------------------------------------------------------------------- reading


def _table(file_name: str, data: bytes) -> list[list]:
    if file_name.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        except Exception as exc:  # noqa: BLE001 - damaged file
            raise http_error(422, "unreadable_file", "I cannot open this Excel file: it may be damaged or protected.") from exc
        return [list(r) for _, r in zip(range(MAX_ROWS), sheet.iter_rows(values_only=True))]
    if not file_name.lower().endswith((".csv", ".txt", ".tsv")):
        raise http_error(422, "format", "I can read CSV and Excel (.xlsx) files.")
    text = ""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    head = text[:4000]
    sep = max(";\t,|", key=lambda c: sum(r.count(c) for r in head.splitlines()[:10]) + (0.5 if c == ";" else 0))
    return [r for _, r in zip(range(MAX_ROWS), csv.reader(io.StringIO(text), delimiter=sep))]


def _header(rows: list[list]) -> int | None:
    """The row with most known names, among the first 15 (there are often titles above)."""
    scores = [sum(1 for c in r if isinstance(c, str) and _recognise(c)) for r in rows[:15]]
    return scores.index(max(scores)) if scores and max(scores) >= 3 else None


def read(file_name: str, data: bytes) -> dict:
    """File → {measurements: [...], columns: [...], ignored: [...], notes: [...]}"""
    if len(data) > MAX_BYTES:
        raise http_error(413, "too_large", "The file is too large: the maximum is 5 MB.")
    rows = [r for r in _table(file_name, data) if any(c not in (None, "") for c in r)]
    if not rows:
        raise http_error(422, "empty", "The file is empty.")
    if (n := noon.header(rows)) is not None:
        return noon.parse(rows, n, _number, _when)
    t = _header(rows)
    if t is None:  # perhaps the names are in the first column and the values beside them
        vertical = [r for r in rows if r and isinstance(r[0], str) and _recognise(r[0])]
        if len(vertical) < 3:
            raise http_error(422, "columns", "I do not recognise the columns of this file. The Data page has a template to fill in.")
        width = max(len(r) for r in vertical)
        rows = [[r[0] for r in vertical]] + [[r[j] if j < len(r) else None for r in vertical] for j in range(1, width)]
        t = 0
    names = rows[t]
    understood = {j: x for j, n in enumerate(names) if n not in (None, "") and (x := _recognise(str(n)))}
    zero_based = {k: any(x["cylinder"] == 0 for x in understood.values() if x["key"] == k) for k in PER_CYLINDER}
    notes: set[str] = set()
    measurements = []
    for r in rows[t + 1:]:
        v, cyl, settings, day, hour, vessel = {}, {}, {}, None, None, None
        for j, x in understood.items():
            cell = r[j] if j < len(r) else None
            if cell in (None, ""):
                continue
            k = x["key"]
            if k in ("date", "hour", "vessel"):
                day, hour, vessel = (cell if k == "date" else day), (cell if k == "hour" else hour), (str(cell).strip() if k == "vessel" else vessel)
                continue
            n = _number(cell)
            if n is None:
                continue
            if k == "setting":
                settings[x["lever"]] = n
            elif x["cylinder"] is not None:
                cyl.setdefault(x["cylinder"] + (1 if zero_based[k] else 0), {})[k] = round(_convert(k, n, x["unit"], notes), 2)
            elif k not in v:
                v[k] = round(_convert(k, n, x["unit"], notes), 4)
        cylinders = [{"n": n, **c} for n, c in sorted(cyl.items())]
        for k in PER_CYLINDER:
            values = [c[k] for c in cylinders if k in c]
            if values and k not in v:
                v[k] = round(sum(values) / len(values), 2)
        if len([k for k in v if k != "rpm"]) < 3:
            continue
        measurements.append({"values": v, "cylinders": cylinders, "adjustments": settings, "vessel": vessel, "taken_at": (q := _when(day, hour)) and q.isoformat()})
    if not measurements:
        raise http_error(422, "no_rows", "I recognise the columns, but find no rows with enough values.")
    columns = [{"column": str(names[j]), "as": x["key"] if x["key"] != "setting" else x["lever"], "cylinder": x["cylinder"]} for j, x in understood.items()]
    return {"measurements": measurements, "columns": columns, "ignored": [str(n) for j, n in enumerate(names) if j not in understood and n not in (None, "")], "notes": sorted(notes)}


def complete(engine: models.Engine, x: dict) -> tuple[dict, float]:
    """Derive what is missing (load, specific consumption) and decide whether scavenge air is absolute or gauge."""
    v = dict(x["values"])
    load = v.pop("load", None)
    if load is None and v.get("power_kw"):
        load = v["power_kw"] / engine.mcr_kw
    if load is None and v.get("rpm"):
        load = (v["rpm"] / engine.mcr_rpm) ** 3
        x.setdefault("warnings", []).append("Load estimated from engine speed: it is approximate.")
    if load is None or not 0.1 <= load <= 1.15:
        raise http_error(422, "load", "The engine load is missing, or the power does not match the vessel's maximum.")
    v.setdefault("power_kw", round(engine.mcr_kw * load))
    consumption = v.pop("consumption", None)
    if v.get("sfoc") is None and consumption:
        v["sfoc"] = round(consumption / v["power_kw"] * 1000, 2)
    v, derived = iso.derive_dt_cooler(v)
    if derived:
        x.setdefault("warnings", []).append(derived)
    expected = ShopCurve(engine.shop_test).at("pscav", load)
    if v.get("pscav") and expected and abs(v["pscav"] + 1.013 - expected) + 0.35 < abs(v["pscav"] - expected):
        v["pscav"] = round(v["pscav"] + 1.013, 3)
        x.setdefault("warnings", []).append("Scavenge air pressure read as gauge and converted to absolute.")
    return v, round(float(load), 3)


def save_file(db: Session, file_name: str, data: bytes, *, source: str = "page", chat_id: str | None = None) -> models.ImportedFile:
    """Read and set aside: the real import comes with the confirmation."""
    content = read(file_name, data)
    fingerprint = hashlib.sha256(data).hexdigest()
    already = db.query(models.ImportedFile).filter_by(fingerprint=fingerprint, status="imported").first()
    n, what = (len(content["noon"]), "noon report") if content.get("kind") == "noon" else (len(content["measurements"]), "measurement")
    f = models.ImportedFile(
        id=analysis.new_id("file"), file_name=file_name[:200], source=source, fingerprint=fingerprint, content=content, status="read", chat_id=chat_id, created_at=clock.now_utc(),
        outcome=f"{n} {what}{'' if n == 1 else 's'}, {len(content['columns'])} columns recognised" + (". This file had already been imported." if already else ""),
    )
    db.add(f)
    db.flush()
    return f


def vessel_of(db: Session, f: models.ImportedFile) -> models.Vessel | None:
    names = {(x.get("vessel") or "").casefold() for x in f.content.get("noon") or f.content["measurements"]} - {""}
    vessels = db.query(models.Vessel).all()
    found = [v for v in vessels if v.name.casefold() in names]
    if len(found) == 1:
        return found[0]
    in_name = [v for v in vessels if v.name.casefold() in f.file_name.casefold()]
    return in_name[0] if not names and len(in_name) == 1 else None


def import_file(db: Session, f: models.ImportedFile, vessel: models.Vessel) -> dict:
    """Create the measurements, in date order. Rows already seen are skipped, wrong ones are reported."""
    if f.status == "imported":
        raise http_error(409, "already_imported", "This file has already been imported.")
    if f.content.get("kind") == "noon":
        added, skipped, errors = noon.load_days(db, vessel, f.content["noon"])
        analysis.check_hull(db, vessel, clock.now_utc())
        f.status = "imported" if added or skipped else "error"
        f.outcome = f"{added} noon report{'' if added == 1 else 's'} added to {vessel.name}" + (f", {skipped} already there" if skipped else "") + ("".join(f". {e}" for e in errors[:3]))
        db.flush()
        return {"created": added, "skipped": skipped, "errors": errors, "vessel": vessel.name}
    created, skipped, errors = [], 0, []
    rows = sorted(enumerate(f.content["measurements"], 1), key=lambda r: r[1].get("taken_at") or "9999")
    for n, x in rows:
        x = {**x, "values": dict(x["values"])}
        if x.get("vessel") and x["vessel"].casefold() != vessel.name.casefold():
            errors.append(f"row {n}: belongs to vessel {x['vessel']}")
            continue
        try:
            v, load = complete(vessel.engine, x)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"row {n}: {http_message(exc) or 'invalid data'}")
            continue
        when = datetime.fromisoformat(x["taken_at"]) if x.get("taken_at") else clock.now_utc()
        if when > clock.now_utc().replace(hour=23, minute=59):
            errors.append(f"row {n}: the date is in the future")
            continue
        fingerprint = hashlib.sha256(json.dumps([vessel.id, when.isoformat() if x.get("taken_at") else "", v], sort_keys=True).encode()).hexdigest()
        if db.query(models.Measurement.id).filter_by(fingerprint=fingerprint).first():
            skipped += 1
            continue
        m = models.Measurement(id=analysis.new_id("mis"), vessel_id=vessel.id, taken_at=when, source="file", file_name=f.file_name, load=load, values=v, cylinders=x.get("cylinders") or [],
                               adjustments=x.get("adjustments") or dict(vessel.engine.adjustments or {}), fingerprint=fingerprint, created_at=clock.now_utc())
        db.add(m)
        db.flush()
        analysis.record(db, vessel, m)
        if x.get("warnings"):
            m.analysis = {**m.analysis, "warnings": m.analysis["warnings"] + x["warnings"]}
        created.append(m.id)
    f.status, f.measurements = ("imported" if created or skipped else "error"), created
    parts = [f"{len(created)} measurement{'' if len(created) == 1 else 's'} added to {vessel.name}"]
    parts += [f"{skipped} already there"] if skipped else []
    parts += [f"{len(errors)} rejected ({'; '.join(errors[:3])})"] if errors else []
    f.outcome = ", ".join(parts)[:500]
    db.flush()
    return {"created": created, "skipped": skipped, "errors": errors, "outcome": f.outcome}


TEMPLATE_CSV = ",".join(
    ["Vessel", "Date", "Load (%)", "Power (kW)", "RPM", "Fuel consumption (kg/h)", "LCV (kJ/kg)", "Intake air temp (°C)", "Cooling water inlet (°C)", "Scavenge air temp (°C)", "Ambient pressure (mbar)",
     "Pscav (bar abs)", "Temp before turbine (°C)", "Temp after turbine (°C)", "TC speed (rpm)", "dp cooler (mmH2O)", "dp filter (mmH2O)", "Back pressure (mmH2O)"]
    + [f"{k} cyl {n}{u}" for k, u in (("Pmax", " (bar)"), ("Pcomp", " (bar)"), ("Exhaust temp", " (°C)")) for n in range(1, 7)]
) + "\n"


def replace_shop_test(db: Session, vessel: models.Vessel, content: dict) -> int:
    """Replace the new-engine curve with the real one: one row per load, values already at ISO conditions."""
    from app.services.mutations import NO_SHOP_TEST_RE

    rows = {}
    for x in content["measurements"]:
        v, engine = dict(x["values"]), vessel.engine
        load = v.pop("load", None) or (v["power_kw"] / engine.mcr_kw if v.get("power_kw") else None)
        if load and load > 1.5:
            load /= 100
        hourly = v.get("fuel_kg_h") or v.get("consumption")  # both are kg/h
        if load and v.get("sfoc") is None and hourly:
            v["sfoc"] = hourly * 1000 / (load * engine.mcr_kw)
        if load and v.get("sfoc"):
            for k in PER_CYLINDER:
                values = [c[k] for c in x.get("cylinders") or [] if c.get(k) is not None]
                if v.get(k) is None and values:
                    v[k] = sum(values) / len(values)
            rows[round(load, 3)] = {"load": round(load, 3), "power_kw": round(load * engine.mcr_kw), **{k: q for k, q in v.items() if k not in ("power_kw", "fuel_kg_h", "consumption")}}
    if len(rows) < 3:
        raise http_error(422, "shop_test", "The shop test needs at least three rows with load and consumption (g/kWh), for example at 50, 75 and 100%.")
    old = vessel.engine.shop_test
    common = set.intersection(*(set(r) for r in rows.values()))
    new = [{k: v for k, v in rows[c].items() if k in common} for c in sorted(rows)]
    # What the test does not report stays from the previous curve, read at the same loads
    previous = ShopCurve(old)
    for r in new:
        for k, v in previous.all(min(max(r["load"], previous.loads[0]), previous.loads[-1])).items():
            r.setdefault(k, round(float(v), 3))
    vessel.engine.shop_test = new
    vessel.notes = re.sub(NO_SHOP_TEST_RE, "", vessel.notes or "").strip()
    db.flush()
    for m in db.query(models.Measurement).filter_by(vessel_id=vessel.id).order_by(models.Measurement.taken_at).all():
        analysis.record(db, vessel, m)
    latest = db.query(models.Measurement).filter_by(vessel_id=vessel.id).order_by(models.Measurement.taken_at.desc()).first()
    if latest is not None:
        vessel.engine.baseline_epoch_at = latest.taken_at
    return len(new)


def to_csv(vessel: models.Vessel, measurements: list[dict]) -> str:
    """Measurements → CSV in the format NAVI reads back. `measurements`: [{at, load, values, cylinders}]"""
    columns = [("Load (%)", lambda x: x["load"] * 100, 1), ("Power (kW)", lambda x: x["values"].get("power_kw"), 0), ("RPM", lambda x: x["values"].get("rpm"), 1),
               ("Fuel consumption (kg/h)", lambda x: x["values"].get("fuel_kg_h"), 1)]
    columns += [(t, lambda x, k=k: x["values"].get(k), d) for t, k, d in [
        ("LCV (kJ/kg)", "lcv", 0), ("Intake air temp (°C)", "t_air", 1), ("Cooling water inlet (°C)", "t_water", 1), ("Scavenge air temp (°C)", "t_scav", 1), ("Ambient pressure (mbar)", "p_ambient", 0),
        ("Pscav (bar abs)", "pscav", 3), ("Temp before turbine (°C)", "t_before_tc", 0), ("Temp after turbine (°C)", "t_after_tc", 0), ("TC speed (rpm)", "tc_speed", 0),
        ("dp cooler (mmH2O)", "dp_cooler", 0), ("dp filter (mmH2O)", "dp_filter", 0), ("Back pressure (mmH2O)", "backpressure", 0)]]
    def scav(x):  # what a performance sheet reports: the temperature, not the difference from the water
        v = x["values"]
        return v.get("t_scav") if v.get("t_scav") is not None else v["t_water"] + v["dt_cooler"] if v.get("t_water") is not None and v.get("dt_cooler") is not None else None

    columns = [(t, (lambda x, f=f: f(x)) if t != "Scavenge air temp (°C)" else scav, d) for t, f, d in columns]
    n = max([len(x["cylinders"]) for x in measurements] + [0])
    for k, name, u in (("pmax", "Pmax", "bar"), ("pcomp", "Pcomp", "bar"), ("t_exh", "Exhaust temp", "°C")):
        columns += [(f"{name} cyl {j + 1} ({u})", lambda x, j=j, k=k: x["cylinders"][j].get(k) if j < len(x["cylinders"]) else None, 1) for j in range(n)]
    number = lambda v, d: "" if v is None else f"{v:.{d}f}"
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["Vessel", "Date", *(c[0] for c in columns)])
    for x in measurements:
        w.writerow([vessel.name, clock.local(x["at"]).strftime("%Y-%m-%d %H:%M"), *(number(f(x), d) for _, f, d in columns)])
    return out.getvalue()
