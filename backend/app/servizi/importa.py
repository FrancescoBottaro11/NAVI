"""Legge i file delle misure (CSV o Excel) come li fanno a bordo: nomi di colonna diversi, unità diverse, tabelle per righe o per colonne.

Non indovina in silenzio: dice quali colonne ha capito, quali no e quali valori ha convertito. Niente entra senza una conferma.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date, datetime, time, timezone

from sqlalchemy.orm import Session

from app import models, tempo
from app.errors import errore_http
from app.servizi import analisi
from app.tecnica.curve import CurvaBanco

MAX_BYTE = 5 * 1024 * 1024
MAX_RIGHE = 2000

# grandezza → espressioni sul nome della colonna ripulito. L'ordine conta: prima le più specifiche.
_REGOLE: list[tuple[str, str]] = [
    ("dp_refrigerante", r"(dp|delta p|press\w* drop|caduta|perdita).*(cooler|sac\b|ac\b|refriger|scambiat)|pd air ic|dp_?refrigerante"),
    ("dp_filtro", r"(dp|delta p|press\w* drop|caduta|perdita).*(filt|af\b)|suction press|pd air comp filter|dp_?filtro"),
    ("contropressione", r"contropress|back ?press|exh\w* gas press.*tc out|pr exh turb out"),
    ("dt_refrigerante", r"dt_?refrigerante|scarto aria acqua"),
    ("p_ambiente", r"barom|ambient press|pressione (esterna|ambiente|atmosferica)|pr baro|bar pressure|p_?ambiente"),
    ("t_acqua", r"(cool\w* water|acqua|c\.?w\.?|sea water|sw).*(sac|a/?c|cooler|inlet|\bin\b|refriger|mare)|te cw ic in|t_?acqua"),
    ("t_aria", r"(blower|compr\w*|t/?c|turbo\w*) ?(intake|in\b|inlet).*(air|temp)|intake air|te air comp in|aria aspir|engine room temp|sala macchine|air temp.*compr|t_?aria\b"),
    ("t_lavaggio", r"scav\w*.*temp|te air scav|temp.*lavaggio|t_?lavaggio"),
    ("pscav", r"scav\w*.*press|scav air (common )?p\b|p ?scav|pr air scav|scavenge press|pressione.*lavaggio|charge air press|boost"),
    ("t_prima_turbina", r"(before|prima).*(t/?c|turb)|(t/?c|turb\w*).*(inlet|\bin\b)|te exh turb in|t_?prima_?turbina"),
    ("t_dopo_turbina", r"(after|dopo).*(t/?c|turb)|(t/?c|turb\w*).*(outlet|\bout\b)|te exh turb out|t_?dopo_?turbina"),
    ("giri_turbo", r"(t/?c|turbo\w*).*(speed|rev|rpm|giri)|giri.*turb|fr tc"),
    ("t_scarico", r"exh\w*.*temp|cyl exh gas|te exh cyl|temp.*scaric|scarico.*temp|t_?scarico"),
    ("pcomp", r"p ?comp|compression p|pressione.*compress|pr cyl comp"),
    ("pmax", r"p ?max|firing press|maximum combustion|combuti?o?n? p|pressione massima|pr cyl max"),
    ("indice", r"fuel (index|pump index|command|rack)|governor index|indice"),
    ("sfoc", r"sfoc|specific fo|consumo specifico|bsfc|spec\w* fuel"),
    ("consumo", r"\bfoc\b|fo consumption|absolute consumption|consumo|fuel cons|me hfo"),
    ("pci", r"\blcv\b|\blhv\b|cv fuel|potere calor|calorific|\bpci\b"),
    ("potenza_kw", r"output|shaft (power|hp)|effective power|power|potenza"),
    ("carico", r"\bload\b|\bmcr\b|carico"),
    ("giri", r"(engine|shaft|me) ?(speed|rpm)|speed.*(rpm|r/min|min)|\bn ?me\b|giri|\brpm\b"),
    ("nave", r"vessel|ship|\bnave\b"),
    ("data", r"date|data\b|datetime|time ?stamp|quando"),
    ("ora", r"^(ora|time|utc)$"),
]
_REGOLE_C = [(k, re.compile(r)) for k, r in _REGOLE]
_CILINDRO = re.compile(r"(?:cyl(?:inder)?|cil(?:indro)?|no|n|unit)?[\s._#-]*(\d{1,2})$")
PER_CILINDRO = ("pmax", "pcomp", "t_scarico")
_REGOLAZIONI = {"pmax offset": "pmax", "pcomp/pscav offset": "compressione", "exhaust valve open": "scarico", "vit": "vit", "injection begin offset": "iniezione", "exhaust valve closing offset": "chiusura"}


def _pulisci(nome: str) -> tuple[str, str]:
    """(nome ripulito, unità fra parentesi)"""
    t = " ".join(str(nome).replace("_", " ").lower().split())
    m = re.search(r"[\[(]([^\])]*)[\])]\s*$", t)
    unita = m.group(1).strip() if m and not re.fullmatch(r"(no\.?|cyl\w*|n)?[\s.-]*\d+", m.group(1).strip()) else ""
    t = re.sub(r"[\[(].*?[\])]", lambda x: " " if x.group(0)[1:-1].strip() == unita else " " + x.group(0)[1:-1], t)
    return re.sub(r"\s+", " ", re.sub(r"[^\w/.\s-]", " ", t)).strip(" .-"), unita


def _riconosci(nome: str) -> dict | None:
    t, unita = _pulisci(nome)
    for frase, leva in _REGOLAZIONI.items():
        if frase in t and "offset" in t or t == frase:
            return {"chiave": "reg", "leva": leva, "cilindro": None, "unita": unita}
    cil = None
    m = _CILINDRO.search(t)
    base = t[: m.start()].strip(" .-_") if m and m.start() > 0 else t
    for k, rx in _REGOLE_C:
        if rx.search(t) or rx.search(base):
            if m and m.start() > 0 and k in PER_CILINDRO:
                cil = int(m.group(1))
            return {"chiave": k, "cilindro": cil, "unita": unita}
    return None


def _numero(v) -> float | None:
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


def _quando(v, ora=None) -> datetime | None:
    if isinstance(v, datetime):
        d = v
    elif isinstance(v, date):
        d = datetime.combine(v, time(12))
    else:
        t, d = str(v or "").strip(), None
        for f in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d-%m-%Y %H:%M", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y"):
            try:
                d = datetime.strptime(t.replace("Z", ""), f)
                break
            except ValueError:
                continue
        if d is None:
            return None
        if d.hour == 0 and d.minute == 0:
            m = re.match(r"(\d{1,2}):(\d{2})", str(ora or ""))
            d = d.replace(hour=int(m[1]), minute=int(m[2])) if m else d.replace(hour=12)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _converti(k: str, v: float, unita: str, note: set[str]) -> float:
    """Tutto nelle unità di Navi: bar assoluti, °C, mmH₂O, kW, kg/h."""
    u = unita.replace(" ", "").replace("²", "2")
    if k in ("pmax", "pcomp", "pscav"):
        if u.startswith("mpa") or (not u and k != "pscav" and v < 30) or (not u and k == "pscav" and v < 0.6):
            v *= 10
            note.add("pressioni convertite da MPa a bar")
        elif u in ("kg/cm2", "kgf/cm2", "kg/cm"):
            v *= 0.980665
            note.add("pressioni convertite da kg/cm² a bar")
        elif u == "kpa":
            v /= 100
            note.add("pressioni convertite da kPa a bar")
        elif u == "psi":
            v *= 0.0689476
            note.add("pressioni convertite da psi a bar")
        if u in ("barg", "bar(g)"):
            v += 1.013
    elif k in ("dp_refrigerante", "dp_filtro", "contropressione"):
        if u in ("mbar", "hpa"):
            v *= 10.2
            note.add("cadute di pressione convertite da mbar a mmH₂O")
        elif u == "bar":
            v *= 10_197
        elif u == "kpa":
            v *= 102
    elif k == "p_ambiente":
        if u == "bar" or v < 2:
            v *= 1000
        elif u == "mmhg" or 700 <= v <= 800:
            v *= 1.33322
    elif k.startswith("t_") and u in ("f", "°f"):
        v = (v - 32) / 1.8
        note.add("temperature convertite da °F a °C")
    elif k == "carico" and v > 1.5:
        v /= 100
    elif k == "potenza_kw":
        if u == "mw" or v < 100 and not u:
            v *= 1000
        elif u in ("hp", "bhp", "ps"):
            v *= 0.7355
            note.add("potenza convertita da cavalli a kW")
    elif k == "consumo":
        v *= {"t/h": 1000, "mt/h": 1000, "t/day": 1000 / 24, "t/giorno": 1000 / 24, "mt": 1000 / 24, "mt/day": 1000 / 24, "t/d": 1000 / 24, "t/24h": 1000 / 24}.get(u, 1)
    elif k == "pci" and v < 100:
        v *= 1000
    return v


# ----------------------------------------------------------------------------------------------------------------- lettura


def _tabella(nome_file: str, dati: bytes) -> list[list]:
    if nome_file.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            foglio = load_workbook(io.BytesIO(dati), read_only=True, data_only=True).worksheets[0]
        except Exception as exc:  # noqa: BLE001 - file rovinato
            raise errore_http(422, "file_illeggibile", "Non riesco ad aprire questo file Excel: forse è rovinato o protetto.") from exc
        return [list(r) for _, r in zip(range(MAX_RIGHE), foglio.iter_rows(values_only=True))]
    if not nome_file.lower().endswith((".csv", ".txt", ".tsv")):
        raise errore_http(422, "formato", "So leggere file CSV ed Excel (.xlsx).")
    for codifica in ("utf-8-sig", "cp1252"):
        try:
            testo = dati.decode(codifica)
            break
        except UnicodeDecodeError:
            continue
    prime = testo[:4000]
    sep = max(";\t,|", key=lambda c: sum(r.count(c) for r in prime.splitlines()[:10]) + (0.5 if c == ";" else 0))
    return [r for _, r in zip(range(MAX_RIGHE), csv.reader(io.StringIO(testo), delimiter=sep))]


def _intestazione(righe: list[list]) -> int | None:
    """La riga che contiene più nomi conosciuti, fra le prime 15 (sopra ci sono spesso dei titoli)."""
    punti = [sum(1 for c in r if isinstance(c, str) and _riconosci(c)) for r in righe[:15]]
    return punti.index(max(punti)) if punti and max(punti) >= 3 else None


def leggi(nome_file: str, dati: bytes) -> dict:
    """File → {misure: [...], colonne: [...], ignorate: [...], note: [...]}"""
    if len(dati) > MAX_BYTE:
        raise errore_http(413, "troppo_grande", "Il file è troppo grande: il massimo è 5 MB.")
    righe = [r for r in _tabella(nome_file, dati) if any(c not in (None, "") for c in r)]
    if not righe:
        raise errore_http(422, "vuoto", "Il file è vuoto.")
    t = _intestazione(righe)
    if t is None:  # forse i nomi stanno nella prima colonna e i valori accanto
        verticale = [r for r in righe if r and isinstance(r[0], str) and _riconosci(r[0])]
        if len(verticale) < 3:
            raise errore_http(422, "colonne", "Non riconosco le colonne di questo file. Nella pagina Dati c'è un modello da compilare.")
        larghezza = max(len(r) for r in verticale)
        righe = [[r[0] for r in verticale]] + [[r[j] if j < len(r) else None for r in verticale] for j in range(1, larghezza)]
        t = 0
    nomi = righe[t]
    capite = {j: x for j, n in enumerate(nomi) if n not in (None, "") and (x := _riconosci(str(n)))}
    zero = {k: any(x["cilindro"] == 0 for x in capite.values() if x["chiave"] == k) for k in PER_CILINDRO}
    note: set[str] = set()
    misure = []
    for r in righe[t + 1:]:
        v, cil, reg, data, ora, nave = {}, {}, {}, None, None, None
        for j, x in capite.items():
            cella = r[j] if j < len(r) else None
            if cella in (None, ""):
                continue
            k = x["chiave"]
            if k in ("data", "ora", "nave"):
                data, ora, nave = (cella if k == "data" else data), (cella if k == "ora" else ora), (str(cella).strip() if k == "nave" else nave)
                continue
            n = _numero(cella)
            if n is None:
                continue
            if k == "reg":
                reg[x["leva"]] = n
            elif x["cilindro"] is not None:
                cil.setdefault(x["cilindro"] + (1 if zero[k] else 0), {})[k] = round(_converti(k, n, x["unita"], note), 2)
            elif k not in v:
                v[k] = round(_converti(k, n, x["unita"], note), 4)
        cilindri = [{"n": n, **c} for n, c in sorted(cil.items())]
        for k in PER_CILINDRO:
            letti = [c[k] for c in cilindri if k in c]
            if letti and k not in v:
                v[k] = round(sum(letti) / len(letti), 2)
        if len([k for k in v if k not in ("giri",)]) < 3:
            continue
        misure.append({"valori": v, "cilindri": cilindri, "regolazioni": reg, "nave": nave, "presa_il": (q := _quando(data, ora)) and q.isoformat()})
    if not misure:
        raise errore_http(422, "senza_righe", "Riconosco le colonne, ma non trovo righe con abbastanza valori.")
    nomi_capiti = [{"colonna": str(nomi[j]), "come": x["chiave"] if x["chiave"] != "reg" else x["leva"], "cilindro": x["cilindro"]} for j, x in capite.items()]
    return {"misure": misure, "colonne": nomi_capiti, "ignorate": [str(n) for j, n in enumerate(nomi) if j not in capite and n not in (None, "")], "note": sorted(note)}


def completa(m: models.Motore, x: dict) -> tuple[dict, float]:
    """Ricava ciò che manca (carico, consumo specifico) e decide se l'aria di lavaggio è assoluta o relativa."""
    v = dict(x["valori"])
    carico = v.pop("carico", None)
    if carico is None and v.get("potenza_kw"):
        carico = v["potenza_kw"] / m.mcr_kw
    if carico is None and v.get("giri"):
        carico = (v["giri"] / m.mcr_giri) ** 3
        x.setdefault("avvisi", []).append("Carico stimato dai giri del motore: è un valore approssimato.")
    if carico is None or not 0.1 <= carico <= 1.15:
        raise errore_http(422, "carico", "Manca il carico del motore, oppure la potenza non torna con quella massima della nave.")
    v.setdefault("potenza_kw", round(m.mcr_kw * carico))
    consumo = v.pop("consumo", None)
    if v.get("sfoc") is None and consumo:
        v["sfoc"] = round(consumo / v["potenza_kw"] * 1000, 2)
    atteso = CurvaBanco(m.prova_banco).a("pscav", carico)
    if v.get("pscav") and atteso and abs(v["pscav"] + 1.013 - atteso) + 0.35 < abs(v["pscav"] - atteso):
        v["pscav"] = round(v["pscav"] + 1.013, 3)
        x.setdefault("avvisi", []).append("Pressione dell'aria di lavaggio letta come relativa e portata ad assoluta.")
    return v, round(float(carico), 3)


def salva_file(db: Session, nome_file: str, dati: bytes, *, origine: str = "pagina", chat_id: str | None = None) -> models.FileImportato:
    """Legge e mette da parte: l'importazione vera arriva con la conferma."""
    letto = leggi(nome_file, dati)
    impronta = hashlib.sha256(dati).hexdigest()
    gia = db.query(models.FileImportato).filter_by(impronta=impronta, stato="importato").first()
    n = len(letto["misure"])
    f = models.FileImportato(id=analisi.nuovo_id("file"), nome_file=nome_file[:200], origine=origine, impronta=impronta, contenuto=letto, stato="letto", chat_id=chat_id, creato_il=tempo.ora_utc(),
                             esito=f"{n} misur{'a' if n == 1 else 'e'}, {len(letto['colonne'])} colonne riconosciute" + (". Questo file era già stato importato." if gia else ""))
    db.add(f)
    db.flush()
    return f


def nave_del_file(db: Session, f: models.FileImportato) -> models.Nave | None:
    nomi = {(x.get("nave") or "").casefold() for x in f.contenuto["misure"]} - {""}
    navi = db.query(models.Nave).all()
    trovate = [n for n in navi if n.nome.casefold() in nomi]
    if len(trovate) == 1:
        return trovate[0]
    in_nome = [n for n in navi if n.nome.casefold() in f.nome_file.casefold()]
    return in_nome[0] if not nomi and len(in_nome) == 1 else None


def importa(db: Session, f: models.FileImportato, nave: models.Nave) -> dict:
    """Crea le misure, in ordine di data. Le righe già viste si saltano, quelle sbagliate si dicono."""
    if f.stato == "importato":
        raise errore_http(409, "gia_importato", "Questo file è già stato importato.")
    create, saltate, errori = [], 0, []
    righe = sorted(enumerate(f.contenuto["misure"], 1), key=lambda r: r[1].get("presa_il") or "9999")
    for n, x in righe:
        x = {**x, "valori": dict(x["valori"])}
        if x.get("nave") and x["nave"].casefold() != nave.nome.casefold():
            errori.append(f"riga {n}: è della nave {x['nave']}")
            continue
        try:
            v, carico = completa(nave.motore, x)
        except Exception as exc:  # noqa: BLE001
            errori.append(f"riga {n}: {getattr(exc, 'detail', {}).get('error', {}).get('message', 'dati non validi')}")
            continue
        quando = datetime.fromisoformat(x["presa_il"]) if x.get("presa_il") else tempo.ora_utc()
        if quando > tempo.ora_utc().replace(hour=23, minute=59):
            errori.append(f"riga {n}: la data è nel futuro")
            continue
        impronta = hashlib.sha256(json.dumps([nave.id, quando.isoformat() if x.get("presa_il") else "", v], sort_keys=True).encode()).hexdigest()
        if db.query(models.Misura.id).filter_by(impronta=impronta).first():
            saltate += 1
            continue
        mis = models.Misura(id=analisi.nuovo_id("mis"), nave_id=nave.id, presa_il=quando, origine="file", nome_file=f.nome_file, carico=carico, valori=v, cilindri=x.get("cilindri") or [], regolazioni=x.get("regolazioni") or dict(nave.motore.regolazioni or {}), impronta=impronta, creata_il=tempo.ora_utc())
        db.add(mis)
        db.flush()
        analisi.registra(db, nave, mis)
        if x.get("avvisi"):
            mis.analisi = {**mis.analisi, "avvisi": mis.analisi["avvisi"] + x["avvisi"]}
        create.append(mis.id)
    f.stato, f.misure = ("importato" if create or saltate else "errore"), create
    parti = [f"{len(create)} misur{'a aggiunta' if len(create) == 1 else 'e aggiunte'} alla {nave.nome}"] + ([f"{saltate} già presenti"] if saltate else []) + ([f"{len(errori)} scartate ({'; '.join(errori[:3])})"] if errori else [])
    f.esito = ", ".join(parti)[:500]
    db.flush()
    return {"create": create, "saltate": saltate, "errori": errori, "esito": f.esito}


MODELLO_CSV = (
    "Nave;Data;Carico (%);Potenza (kW);Giri;Consumo (kg/h);LCV (kJ/kg);Temp aria aspirata (°C);Acqua refrigerante (°C);Pressione ambiente (mbar);Pscav (bar abs);Temp prima turbina (°C);Temp dopo turbina (°C);Giri turbo (rpm);"
    "dp refrigerante (mmH2O);dp filtro (mmH2O);Contropressione (mmH2O);"
    + ";".join(f"{k} cil {n}{u}" for k, u in (("Pmax", " (bar)"), ("Pcomp", " (bar)"), ("Temp scarico", " (°C)")) for n in range(1, 7)) + "\n"
)


def prova_banco(db: Session, nave: models.Nave, letto: dict) -> int:
    """Sostituisce la curva del motore da nuovo con quella vera: una riga per carico, valori già alle condizioni ISO."""
    righe = {}
    for x in letto["misure"]:
        v, m = dict(x["valori"]), nave.motore
        carico = v.pop("carico", None) or (v["potenza_kw"] / m.mcr_kw if v.get("potenza_kw") else None)
        if carico and carico > 1.5:
            carico /= 100
        if carico and v.get("sfoc") is None and v.get("consumo_kg_h"):
            v["sfoc"] = v["consumo_kg_h"] * 1000 / (carico * m.mcr_kw)
        if carico and v.get("sfoc"):
            for k in PER_CILINDRO:
                valori = [c[k] for c in x.get("cilindri") or [] if c.get(k) is not None]
                if v.get(k) is None and valori:
                    v[k] = sum(valori) / len(valori)
            righe[round(carico, 3)] = {"carico": round(carico, 3), "potenza_kw": round(carico * m.mcr_kw), **{k: q for k, q in v.items() if k not in ("potenza_kw", "consumo_kg_h")}}
    if len(righe) < 3:
        raise errore_http(422, "banco", "Per la prova al banco servono almeno tre righe con carico e consumo (g/kWh), per esempio al 50, 75 e 100%.")
    vecchia = nave.motore.prova_banco
    comuni = set.intersection(*(set(r) for r in righe.values()))
    nuova = [{k: v for k, v in righe[c].items() if k in comuni} for c in sorted(righe)]
    # Quello che la prova non riporta resta dalla curva di prima, letto agli stessi carichi
    prima = CurvaBanco(vecchia)
    for r in nuova:
        for k, v in prima.tutto(min(max(r["carico"], prima.carichi[0]), prima.carichi[-1])).items():
            r.setdefault(k, round(float(v), 3))
    nave.motore.prova_banco = nuova
    nave.note = re.sub(r"\s*Prova al banco non inserita:.*?quella vera\.", "", nave.note or "").strip()
    db.flush()
    for mis in db.query(models.Misura).filter_by(nave_id=nave.id).order_by(models.Misura.presa_il).all():
        analisi.registra(db, nave, mis)
    return len(nuova)


def in_csv(nave: models.Nave, misure: list[dict]) -> str:
    """Misure → CSV nello stesso formato che Navi sa rileggere. `misure`: [{quando, carico, valori, cilindri}]"""
    colonne = [("Carico (%)", lambda x: x["carico"] * 100, 1), ("Potenza (kW)", lambda x: x["valori"].get("potenza_kw"), 0), ("Giri", lambda x: x["valori"].get("giri"), 1), ("Consumo (kg/h)", lambda x: x["valori"].get("consumo_kg_h"), 1)]
    colonne += [(t, lambda x, k=k: x["valori"].get(k), d) for t, k, d in [
        ("LCV (kJ/kg)", "pci", 0), ("Temp aria aspirata (°C)", "t_aria", 1), ("Acqua refrigerante (°C)", "t_acqua", 1), ("Pressione ambiente (mbar)", "p_ambiente", 0), ("Pscav (bar abs)", "pscav", 3), ("Temp prima turbina (°C)", "t_prima_turbina", 0),
        ("Temp dopo turbina (°C)", "t_dopo_turbina", 0), ("Giri turbo (rpm)", "giri_turbo", 0), ("dp refrigerante (mmH2O)", "dp_refrigerante", 0), ("dp filtro (mmH2O)", "dp_filtro", 0), ("Contropressione (mmH2O)", "contropressione", 0)]]
    n = max([len(x["cilindri"]) for x in misure] + [0])
    for k, nome, u in (("pmax", "Pmax", "bar"), ("pcomp", "Pcomp", "bar"), ("t_scarico", "Temp scarico", "°C")):
        colonne += [(f"{nome} cil {j + 1} ({u})", lambda x, j=j, k=k: x["cilindri"][j].get(k) if j < len(x["cilindri"]) else None, 1) for j in range(n)]
    num = lambda v, d: "" if v is None else f"{v:.{d}f}".replace(".", ",")
    righe = [";".join(["Nave", "Data", *(c[0] for c in colonne)])]
    righe += [";".join([nave.nome, tempo.locale(x["quando"]).strftime("%d/%m/%Y %H:%M"), *(num(f(x), d) for _, f, d in colonne)]) for x in misure]
    return "\n".join(righe) + "\n"
