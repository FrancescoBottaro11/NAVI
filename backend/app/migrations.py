"""Upgrade of a legacy Italian SQLite database (version 1) to the English schema (version 2).

Safe by construction: a backup copy is taken first, everything happens in one SQLite transaction, legacy tables are dropped
only after the row counts match, and any failure rolls back leaving the original file untouched. Ids and timestamps are
copied as they are. Free text written by people or by NAVI in the past (titles, notes, chat messages) stays as it was.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.dialects import sqlite
from sqlalchemy.schema import CreateIndex, CreateTable

logger = logging.getLogger(__name__)

VERSION = 6
# Columns added after version 2: (table, column, SQL type). All nullable, so older rows need nothing.
ADDED = [("noon_reports", "total_fuel_t", "FLOAT"), ("engines", "baseline_epoch_at", "DATETIME"),
         ("noon_reports", "draft_m", "FLOAT"), ("measurements", "flagged_unreliable", "BOOLEAN"), ("measurements", "flag_reason", "VARCHAR(200)"),
         ("savings", "confidence_status", "VARCHAR(16)"), ("savings", "ci_95_g_kwh", "FLOAT"), ("savings", "n_before", "INTEGER"), ("savings", "n_after", "INTEGER"),
         ("vessel_messages", "sent_at", "DATETIME")]


class MigrationError(RuntimeError):
    pass


# ------------------------------------------------------------------------------------------------------------- value maps

FUELS = {"GNL": "LNG"}
VESSEL_TYPES = {"portacontainer": "container_ship", "rinfusiera": "bulk_carrier", "petroliera": "oil_tanker", "chimichiera": "chemical_tanker", "gasiera": "gas_carrier", "altro": "other"}
VESSEL_STATUS = {"in navigazione": "at_sea", "in porto": "in_port"}
CONTROL = {"elettronico": "electronic", "camme": "camshaft"}
SOURCES = {"mano": "manual", "prova": "test"}
SEVERITY = {"alta": "high", "media": "medium", "bassa": "low"}
DIAGNOSIS_STATUS = {"aperta": "open", "in_lavorazione": "in_progress", "risolta": "resolved", "ignorata": "dismissed"}
INTERVENTION_STATUS = {"da_fare": "todo", "in_corso": "in_progress", "fatto": "done"}
LOCATIONS = {"in mare": "at_sea", "in porto": "in_port", "in bacino": "dry_dock"}
OPTIMIZATION_STATUS = {"calcolata": "calculated", "proposta": "proposed", "applicata": "applied", "verificata": "verified", "scartata": "discarded"}
SAVING_SOURCES = {"regolazione": "adjustment", "intervento": "intervention"}
REPORT_KINDS = {"nave": "vessel", "flotta": "fleet"}
MESSAGE_STATUS = {"bozza": "draft", "consegnato": "delivered"}
FILE_SOURCES = {"pagina": "page", "cartella": "inbox"}
FILE_STATUS = {"letto": "read", "importato": "imported", "errore": "error", "scartato": "discarded"}
ROLES = {"utente": "user"}
TURN_OUTCOMES = {"fornitore": "provider", "strumento_fallito": "tool_failed", "errore": "error"}
ACTION_STATUS = {
    "in_attesa": "pending", "in_esecuzione": "running", "eseguita": "executed", "confermata": "confirmed", "annullata": "undone",
    "rifiutata": "rejected", "scaduta": "expired", "superata": "superseded", "errore": "error", "non_eseguita": "not_executed",
}
RESULT_CODES = {
    "cambiato": "changed", "non_trovato": "not_found", "duplicato": "duplicate", "non_disponibile": "unavailable",
    "non_valido": "invalid", "dati_mancanti": "missing_data", "errore": "error", "scaduta": "expired", "superata": "superseded",
}
DECIDED_BY = {"pulsante": "button", "testo": "text", "sistema": "system"}
FAULTS = {
    "filtro_aria": "air_filter", "compressore_sporco": "fouled_compressor", "turbina_sporca": "fouled_turbine", "refrigerante_aria": "fouled_air_cooler",
    "refrigerante_acqua": "low_cooling_water", "contropressione_alta": "high_backpressure", "anticipo_basso": "retarded_injection",
    "iniettori_consumati": "worn_injectors", "potere_calorifico": "wrong_lcv", "sensore_potenza": "power_sensor_fault", "iniettore": "worn_injector",
    "iniettore_bloccato": "blocked_injector", "valvola_scarico": "leaking_exhaust_valve", "fasce_consumate": "worn_piston_rings",
    "cilindro_sbilanciato": "unbalanced_cylinder", "sensore_temperatura": "temp_sensor_fault", "carena_sporca": "fouled_hull",
}
CHANNELS = {
    "t_scarico": "t_exh", "t_prima_turbina": "t_before_tc", "t_dopo_turbina": "t_after_tc", "giri_turbo": "tc_speed",
    "dp_refrigerante": "dp_cooler", "dp_filtro": "dp_filter", "dt_refrigerante": "dt_cooler", "contropressione": "backpressure",
    "indice": "fuel_index", "t_aria": "t_air", "t_acqua": "t_water", "p_ambiente": "p_ambient", "pci": "lcv", "t_lavaggio": "t_scav",
}
LEVERS = {"compressione": "compression_ratio", "scarico": "exhaust_open", "iniezione": "injection_timing", "chiusura": "exhaust_close"}
SETTINGS = {
    "prezzo_vlsfo": "price_vlsfo", "prezzo_hsfo": "price_hsfo", "prezzo_mgo": "price_mgo", "prezzo_gnl": "price_lng",
    "co2_ue_eur": "eu_co2_eur", "cambio_eur_usd": "eur_usd_rate", "data_prezzi": "price_date",
}
CONSTRAINTS = {"pmax_alto": "pmax_high", "salita": "pressure_rise", "t_prima_turbina": "t_before_tc", "giri_turbo": "tc_speed"}
TRIAL_KINDS = {"partenza": "start", "esplora": "explore", "migliora": "improve", "conferma": "confirm", "misura": "measurement"}
TOOLS = {
    "stato_flotta": "fleet_status", "leggi_nave": "get_vessel", "diagnostica": "diagnose", "leggi_cilindri": "get_cylinders", "andamento": "get_trend",
    "curva_motore": "engine_curve", "confronta_navi": "compare_vessels", "calcola_risparmio": "calculate_savings",
    "simula_regolazione": "simulate_adjustment", "leggi_misure": "get_measurements", "leggi_interventi": "get_interventions",
    "leggi_ottimizzazioni": "get_optimizations", "leggi_impostazioni": "get_settings", "cerca_conoscenza": "search_knowledge",
    "leggi_ricordi": "get_memories", "leggi_rapporti": "get_reports", "storico_azioni": "action_history", "riepilogo_oggi": "today_summary",
    "apri_pagina": "open_page", "ottimizza_regolazioni": "optimize_adjustments", "applica_regolazione": "apply_adjustment",
    "crea_intervento": "create_intervention", "aggiorna_intervento": "update_intervention", "elimina_intervento": "delete_intervention",
    "segna_diagnosi": "update_diagnosis", "imposta_prezzo": "set_price", "crea_rapporto": "create_report", "prepara_messaggio": "draft_message",
    "aggiungi_misura": "add_measurement", "importa_file": "import_file", "crea_nave": "create_vessel", "modifica_nave": "update_vessel",
    "elimina_nave": "delete_vessel", "ricorda": "remember", "dimentica": "forget", "decidi_proposta": "decide_proposal", "annulla_azione": "undo_action",
}
CARD_TYPES = {
    "classifica": "ranking", "nave": "vessel", "diagnosi": "diagnosis", "misura": "measurement", "cilindri": "cylinders", "grafico": "trend",
    "curva": "curve", "confronto": "comparison", "risparmio": "savings", "simulazione": "simulation", "regolazione": "optimization",
    "interventi": "interventions", "prezzi": "prices", "termine": "term", "rapporti": "reports", "rapporto": "report", "messaggio": "message",
    "navigazione": "navigate", "oggi": "today",
}
REF_TYPES = {"motore": "engine", "intervento": "intervention", "diagnosi": "diagnosis", "impostazione": "setting", "rapporto": "report", "messaggio": "message", "ricordo": "memory", "misura": "measurement", "nave": "vessel"}
HEALTH = {"senza_dati": "no_data", "dato": "data", "allarme": "alarm", "attenzione": "warning"}
FAMILIES = {"aria": "air", "scarico": "exhaust", "iniezione": "injection", "cilindro": "cylinder", "misura": "measurement", "motore": "engine", "scafo": "hull"}
PAGES = {"/flotta": "/fleet", "/diagnosi": "/problems", "/ottimizza": "/optimize", "/interventi": "/interventions", "/dati": "/data", "/rapporti": "/reports", "/impostazioni": "/settings", "/navi/": "/vessels/", "?nave=": "?vessel="}

# Keys inside stored JSON documents
KEYS = {
    **CHANNELS, **LEVERS, **SETTINGS, "potenza_kw": "power_kw", "giri": "rpm", "consumo_kg_h": "fuel_kg_h", "consumo": "consumption",
    "carico": "load", "atteso": "expected", "scostamenti": "deviations", "spreco_g": "excess_g", "consumo_su": "sfoc_rise",
    "spiegato_g": "explained_g", "affidabile": "reliable", "avvisi": "warnings", "valori": "values", "valore": "value", "cilindri": "cylinders",
    "cilindro": "cylinder", "regolazioni": "adjustments", "nave": "vessel", "nave_id": "vessel_id", "navi": "vessels", "presa_il": "taken_at",
    "chiave": "key", "nome": "name", "scarto": "delta", "unita": "unit", "peso": "weight", "tipo": "type", "stato": "status",
    "limite": "limit", "prima": "before", "dopo": "after", "assi": "axes", "sicurezza": "confidence", "incertezza": "uncertainty",
    "modo": "mode", "sicurezza_consiglio": "advice_confidence", "avvertenze": "warnings", "misure": "measurements", "colonne": "columns",
    "colonna": "column", "come": "as", "ignorate": "ignored", "note": "notes", "guasto": "fault", "fiducia": "confidence",
    "gravita": "severity", "costo_g_kwh": "cost_g_kwh", "intensita": "intensity", "prove": "evidence", "nota": "note", "famiglia": "family",
    "misura_id": "measurement_id", "diagnosi_id": "diagnosis_id", "ottimizzazione_id": "optimization_id", "intervento_id": "intervention_id",
    "titolo": "title", "descrizione": "description", "priorita": "priority", "dove": "location", "scadenza": "due_date", "scaduto": "overdue",
    "versione": "version", "creato_il": "created_at", "creata_il": "created_at", "completato_il": "completed_at", "aperta_il": "opened_at",
    "chiusa_il": "closed_at", "applicata_il": "applied_at", "verificata_il": "verified_at", "risparmio_usd_giorno": "saving_usd_day",
    "diagnosi": "diagnoses", "interventi": "interventions", "risparmi": "savings", "voci": "items", "prezzi": "prices", "data": "date",
    "flotta": "fleet", "totali": "totals", "andamento": "trend", "ottimizzazione": "optimization", "punti": "points", "quando": "at",
    "decimali": "decimals", "riferimento": "reference", "relativo": "relative", "rotta": "route", "rotta_nome": "route_name",
    "avanzamento": "progress", "velocita_nodi": "speed_knots", "velocita": "speed", "carburante": "fuel", "carburante_nome": "fuel_name",
    "direttore": "chief_engineer", "dimostrativa": "is_demo", "motore": "engine", "semaforo": "health", "sfoc_atteso": "sfoc_expected",
    "spreco": "waste", "spreco_motore": "waste_engine", "spreco_carena": "waste_hull", "consumo_t_giorno": "fuel_t_day",
    "costo_tonnellata": "cost_per_tonne", "ultima_misura": "last_measurement", "problemi": "problems", "voto": "rating", "linea": "line", "ultima": "latest", "ottenuto": "attained",
    "richiesto": "required", "rapporto": "ratio", "t_giorno": "t_day", "usd_giorno": "usd_day", "usd_anno": "usd_year", "t_anno": "t_year",
    "co2_t_anno": "co2_t_year", "quota_ue": "eu_share", "giorni_mare_anno": "sea_days_per_year", "portata_dwt": "dwt", "anno": "year",
    "scheda_motore": "engine_card", "costruttore": "maker", "modello": "model", "alesaggio_mm": "bore_mm", "corsa_mm": "stroke_mm",
    "mcr_giri": "mcr_rpm", "controllo": "control", "turbo_modello": "tc_model", "turbo_numero": "tc_count", "ordine_scoppio": "firing_order",
    "limiti": "limits", "leve": "levers", "minimo": "min", "massimo": "max", "passo": "step", "spiegazione": "explanation", "attuale": "current",
    "misura": "measurement", "grandezze": "quantities", "diagnosi_chiuse": "closed_diagnoses", "scorrimento_pct": "slip_pct",
    "letto": "raw", "unita_scarto": "delta_unit", "decimali_scarto": "delta_decimals", "origine": "source", "nome_file": "file_name",
    "ambiente": "ambient", "g_kwh": "g_kwh", "spesa": "cost", "semplice": "plain", "perche_consuma": "why_fuel", "rimedio": "remedy",
    "durata": "duration", "urgenza": "urgency", "si_regola": "adjustable", "partenza": "baseline", "consigliata": "recommended",
    "vincoli": "constraints", "carta": "chart", "risparmio_g_kwh": "saving_g_kwh", "incertezza_g_kwh": "uncertainty_g_kwh",
    "risparmio": "saving", "risparmio_verificato_g_kwh": "verified_saving_g_kwh", "simulata": "simulated", "simulato": "simulated",
    "cambia": "changes", "testo": "text", "oggetto": "subject", "destinatario": "recipient", "scelto": "selected", "altre": "more",
    "domanda": "question", "differenza_g_kwh": "delta_g_kwh", "dentro_i_limiti": "within_limits", "da": "from", "a": "to", "dal": "since", "t_finora": "t_so_far", "usd_finora": "usd_so_far",
    "risparmio_usd_finora": "saving_usd_so_far", "nox": "nox", "salita": "pressure_rise",
}


def _walk(x):
    """Rename keys (and the few enumerated values) inside a stored view document, at any depth."""
    if isinstance(x, list):
        return [_walk(v) for v in x]
    if not isinstance(x, dict):
        return x
    out = {}
    for k, v in x.items():
        key = KEYS.get(k, k)
        # "controllo" is both the engine control type and the check to do before acting
        if k == "controllo" and v not in CONTROL:
            key = "check"
        for old, new in (("_scarto", "_delta"), ("_stato", "_status")):
            if k.endswith(old):
                key = KEYS.get(k[: -len(old)], k[: -len(old)]) + new
        if isinstance(v, str):
            v = _value(key, v)
        else:
            v = _walk(v)
        out[key] = v
    return out


def _value(key: str, v: str) -> str:
    maps = {
        "fuel": FUELS, "fault": FAULTS, "severity": SEVERITY, "priority": SEVERITY, "location": LOCATIONS, "control": CONTROL, "health": HEALTH,
        "family": FAMILIES, "key": {**CHANNELS, **LEVERS, **SETTINGS, **CONSTRAINTS, "scorrimento": "slip"},
        "status": {**DIAGNOSIS_STATUS, **INTERVENTION_STATUS, **OPTIMIZATION_STATUS, **ACTION_STATUS, **HEALTH},
        **{f"{c}_status": HEALTH for c in ("pmax", "pcomp", "t_exh")}, "type": {**VESSEL_TYPES, **REPORT_KINDS},
        "source": {**SOURCES, **SAVING_SOURCES}, "mode": {"prove": "trials", "piano": "plan"},
    }
    return maps.get(key, {}).get(v, v)


def _rename(d: dict | None, keys: dict) -> dict:
    return {keys.get(k, k): v for k, v in (d or {}).items()}


def _values(d):
    return _rename(d, KEYS)


def _cylinders(rows):
    return [_rename(c, {**CHANNELS, "cilindro": "cylinder"}) for c in rows or []]


def _analysis(a):
    a = _rename(a, KEYS)
    for k in ("iso", "expected", "deviations"):
        if isinstance(a.get(k), dict):
            a[k] = _rename(a[k], CHANNELS)
    return a


def _shop_test(rows):
    return [_rename(r, KEYS) for r in rows or []]


def _limits(d):
    return _rename(d, {"salita": "pressure_rise", "t_prima_turbina": "t_before_tc", "giri_turbo": "tc_speed"})


def _simulation(s):
    s = _rename(s, {"seme": "seed", "guasti": "faults"})
    if "coeff" in s:
        s["coeff"] = _rename(s["coeff"], {
            "sfoc_scarico2": "sfoc_exh_open2", "scarico_ottimo": "exh_open_optimum", "nox_scarico": "nox_exh_open", "t_scarico": "t_exh_open",
            "giri_pmax": "tc_pmax", "giri_scarico": "tc_exh_open",
        })
    if "faults" in s:
        s["faults"] = [{"code": FAULTS.get(f.get("codice"), f.get("codice")), "intensity": f.get("intensita"), "cylinder": f.get("cilindro")} for f in s["faults"]]
    return s


def _evidence(rows):
    from app.physics.channels import QUANTITIES

    out = []
    for e in _walk(rows or []):
        if e.get("key") == "slip":
            e["name"] = "Speed lost at the same power"
        elif e.get("key") in QUANTITIES:
            e["name"] = QUANTITIES[e["key"]].name
        out.append(e)
    return out


def _trials(rows):
    return [{"x": _rename(t.get("x"), LEVERS), "sfoc": t.get("sfoc"), "ok": t.get("ok"), "kind": TRIAL_KINDS.get(t.get("tipo"), t.get("tipo")), "expected": t.get("atteso")} for t in rows or []]


def _constraints(rows):
    from app.physics.twin import CONSTRAINT_NAMES

    out = []
    for c in _walk(rows or []):
        if c.get("key") in CONSTRAINT_NAMES:
            c["name"], c["unit"] = CONSTRAINT_NAMES[c["key"]]
        out.append(c)
    return out


def _chart(c):
    c = _walk(c or {})
    if "axes" in c:
        c["axes"] = [LEVERS.get(a, a) for a in c["axes"]]
    return c


def _imported(c):
    c = _rename(c, {"misure": "measurements", "colonne": "columns", "ignorate": "ignored", "note": "notes"})
    c["measurements"] = [{
        "values": _values(m.get("valori")), "cylinders": _cylinders(m.get("cilindri")), "adjustments": _rename(m.get("regolazioni"), LEVERS),
        "vessel": m.get("nave"), "taken_at": m.get("presa_il"), **({"warnings": m["avvisi"]} if "avvisi" in m else {}),
    } for m in c.get("measurements", [])]
    c["columns"] = [{"column": x.get("colonna"), "as": {**CHANNELS, **LEVERS, "carico": "load", "potenza_kw": "power_kw", "giri": "rpm", "consumo": "consumption", "nave": "vessel", "data": "date", "ora": "time"}.get(x.get("come"), x.get("come")), "cylinder": x.get("cilindro")} for x in c.get("columns", [])]
    return c


def _sources(rows):
    out = []
    for s in rows or []:
        href = s.get("href", "")
        for old, new in PAGES.items():
            href = href.replace(old, new)
        out.append({"label": s.get("etichetta", s.get("label", "")), "href": href})
    return out


def _cards(rows):
    out = []
    for c in rows or []:
        data = c.get("dati", c.get("data"))
        data = _walk(data)
        if isinstance(data, dict) and isinstance(data.get("href"), str):
            data["href"] = _sources([{"href": data["href"]}])[0]["href"]
        out.append({"type": CARD_TYPES.get(c.get("tipo"), c.get("tipo")), "data": data})
    return out


def _message_actions(rows):
    out = []
    for a in rows or []:
        out.append({"action_id": a.get("azione_id"), "kind": TOOLS.get(a.get("tipo"), a.get("tipo")), "status": ACTION_STATUS.get(a.get("stato"), a.get("stato")),
                    "title": a.get("titolo"), "label": a.get("etichetta"), "details": _details(a.get("dettagli")), "areas": []})
    return out


def _details(rows):
    return [{"name": r.get("nome", r.get("name")), "value": r.get("valore", r.get("value"))} for r in rows or []]


def _attachments(rows):
    if rows is None:
        return None
    return [{"id": a.get("id"), "file_name": a.get("nome_file"), "status": FILE_STATUS.get(a.get("stato"), a.get("stato")), "summary": a.get("riassunto")} for a in rows]


def _snapshot(s):
    if not s:
        return s
    diagnoses = {
        k: {"status": DIAGNOSIS_STATUS.get(d.get("stato"), d.get("stato")), "measurement_id": d.get("misura_id"), "confidence": d.get("fiducia"),
            "severity": SEVERITY.get(d.get("gravita"), d.get("gravita")), "cost_g_kwh": d.get("costo_g_kwh"), "intensity": d.get("intensita"),
            "evidence": _evidence(d.get("prove")), "note": d.get("nota"), "closed": d.get("chiusa")}
        for k, d in s.get("diagnosi", {}).items()
    }
    return {
        "adjustments": _rename(s.get("regolazioni"), LEVERS), "simulation": _simulation(s.get("simulazione")), "measurements": s.get("misure", []),
        "savings": s.get("risparmi", []), "diagnoses": diagnoses, "optimizations": {k: OPTIMIZATION_STATUS.get(v, v) for k, v in s.get("ottimizzazioni", {}).items()},
    }


def _params(kind: str, p: dict) -> dict:
    """Parameters of actions still to be confirmed or undone."""
    p = dict(p or {})
    if kind == "apply_adjustment":
        return {"optimization_id": p.get("ottimizzazione_id"), "baseline": _rename(p.get("partenza"), LEVERS)}
    if kind == "add_measurement":
        return {"vessel_id": p.get("nave_id"), "load": p.get("carico"), "values": _values(p.get("valori"))}
    if kind == "import_file":
        return {"file_id": p.get("file_id"), "vessel_id": p.get("nave_id")}
    if kind == "create_vessel":
        d = _rename(p.get("dati"), KEYS)
        if "nome" in (p.get("dati") or {}):
            d["name"] = p["dati"]["nome"]
        d["type"] = VESSEL_TYPES.get(d.get("type"), d.get("type"))
        d["control"] = CONTROL.get(d.get("control"), d.get("control"))
        d["fuel"] = FUELS.get(d.get("fuel"), d.get("fuel"))
        return {"data": {k: v for k, v in d.items() if v is not None}}
    if kind == "update_vessel":
        def side(d):
            d = _walk(d or {})
            if "type" in d:
                d["type"] = VESSEL_TYPES.get(d["type"], d["type"])
            return d
        return {"changes": side(p.get("cambi")), "before": side(p.get("prima"))}
    if kind == "delete_intervention":
        return {"version": p.get("versione")}
    if kind == "create_intervention":
        return {"diagnosis_id": p.get("diagnosi_id"), "diagnosis_status": DIAGNOSIS_STATUS.get(p.get("stato_diagnosi"), p.get("stato_diagnosi"))}
    if kind == "update_intervention":
        return {"before": _walk(p.get("prima")), "snapshot": _snapshot(p.get("foto"))}
    if kind == "update_diagnosis":
        before = p.get("prima") or {}
        return {"before": {"status": DIAGNOSIS_STATUS.get(before.get("stato"), before.get("stato")), "note": before.get("nota", "")}}
    if kind == "set_price":
        return {"before": p.get("prima"), "date": p.get("data")}
    if kind == "remember":
        return {"name_before": p.get("nome_prima")}
    return p


def _turn_tools(rows):
    return [{"name": TOOLS.get(t.get("nome"), t.get("nome")), "duration_ms": t.get("durata_ms"), "outcome": t.get("esito"), **({"error": t["errore"]} if "errore" in t else {})} for t in rows or []]


def _turn_actions(rows):
    return [{"kind": TOOLS.get(a.get("tipo"), a.get("tipo")), "status": ACTION_STATUS.get(a.get("stato"), a.get("stato")), "action_id": a.get("azione_id")} for a in rows or []]


# ------------------------------------------------------------------------------------------------------------- tables


def _m(mapping):
    return lambda v: mapping.get(v, v)


def _j(f):
    """Apply `f` to a JSON column."""
    def convert(v):
        return None if v is None else json.dumps(f(json.loads(v)), ensure_ascii=False)
    return convert


# old table → (new table, {new column: (old column, converter)}). Columns not listed keep name and value.
def _plan() -> dict[str, tuple[str, dict]]:
    same = lambda v: v
    r = lambda old, f=same: (old, f)
    return {
        "utenti": ("users", {"name": r("nome"), "created_at": r("creato_il")}),
        "navi": ("vessels", {
            "name": r("nome"), "type": r("tipo", _m(VESSEL_TYPES)), "year": r("anno"), "dwt": r("portata_dwt"), "route_name": r("rotta_nome"),
            "route": r("rotta"), "progress": r("avanzamento"), "speed_knots": r("velocita_nodi"), "status": r("stato", _m(VESSEL_STATUS)),
            "fuel": r("carburante", _m(FUELS)), "sea_days_per_year": r("giorni_mare_anno"), "eu_share": r("quota_ue"), "chief_engineer": r("direttore"),
            "is_demo": r("dimostrativa"), "notes": r("note"), "created_at": r("creata_il"),
        }),
        "motori": ("engines", {
            "vessel_id": r("nave_id"), "maker": r("costruttore"), "model": r("modello"), "cylinders": r("cilindri"), "bore_mm": r("alesaggio_mm"),
            "stroke_mm": r("corsa_mm"), "mcr_rpm": r("mcr_giri"), "control": r("controllo", _m(CONTROL)), "tc_model": r("turbo_modello"),
            "tc_count": r("turbo_numero"), "firing_order": r("ordine_scoppio"), "shop_test": r("prova_banco", _j(_shop_test)), "limits": r("limiti", _j(_limits)),
            "adjustments": r("regolazioni", _j(lambda d: _rename(d, LEVERS))), "simulation": r("simulazione", _j(_simulation)),
        }),
        "misure": ("measurements", {
            "vessel_id": r("nave_id"), "taken_at": r("presa_il"), "source": r("origine", _m(SOURCES)), "file_name": r("nome_file"), "load": r("carico"),
            "values": r("valori", _j(_values)), "cylinders": r("cilindri", _j(_cylinders)), "analysis": r("analisi", _j(_analysis)),
            "adjustments": r("regolazioni", _j(lambda d: _rename(d, LEVERS))), "fingerprint": r("impronta"), "created_at": r("creata_il"),
        }),
        "rapporti_giornalieri": ("noon_reports", {
            "vessel_id": r("nave_id"), "day": r("giorno"), "sea_hours": r("ore_mare"), "miles": r("miglia"), "speed": r("velocita"), "load": r("carico"),
            "consumption_t": r("consumo_t"), "excess_t": r("spreco_t"), "wind_beaufort": r("vento_beaufort"), "slip_pct": r("scorrimento_pct"),
        }),
        "diagnosi": ("diagnoses", {
            "vessel_id": r("nave_id"), "measurement_id": r("misura_id"), "fault": r("guasto", _m(FAULTS)), "cylinder": r("cilindro"), "confidence": r("fiducia"),
            "severity": r("gravita", _m(SEVERITY)), "cost_g_kwh": r("costo_g_kwh"), "intensity": r("intensita"), "evidence": r("prove", _j(_evidence)),
            "status": r("stato", _m(DIAGNOSIS_STATUS)), "note": r("nota"), "opened_at": r("aperta_il"), "updated_at": r("aggiornata_il"), "closed_at": r("chiusa_il"),
        }),
        "interventi": ("interventions", {
            "vessel_id": r("nave_id"), "diagnosis_id": r("diagnosi_id"), "title": r("titolo"), "description": r("descrizione"), "priority": r("priorita", _m(SEVERITY)),
            "location": r("dove", _m(LOCATIONS)), "due_date": r("scadenza"), "status": r("stato", _m(INTERVENTION_STATUS)), "saving_usd_day": r("risparmio_usd_giorno"),
            "version": r("versione"), "created_at": r("creato_il"), "completed_at": r("completato_il"),
        }),
        "ottimizzazioni": ("optimizations", {
            "vessel_id": r("nave_id"), "measurement_id": r("misura_id"), "load": r("carico"), "baseline": r("partenza", _j(lambda d: _rename(d, LEVERS))),
            "recommended": r("consigliata", _j(lambda d: _rename(d, LEVERS))), "trials": r("prove", _j(_trials)), "constraints": r("vincoli", _j(_constraints)),
            "chart": r("carta", _j(_chart)), "saving_g_kwh": r("risparmio_g_kwh"), "uncertainty_g_kwh": r("incertezza_g_kwh"), "status": r("stato", _m(OPTIMIZATION_STATUS)),
            "verification_measurement_id": r("misura_verifica_id"), "verified_saving_g_kwh": r("risparmio_verificato_g_kwh"), "created_at": r("creata_il"),
            "applied_at": r("applicata_il"), "verified_at": r("verificata_il"),
        }),
        "risparmi": ("savings", {
            "vessel_id": r("nave_id"), "source": r("origine", _m(SAVING_SOURCES)), "source_id": r("origine_id"), "description": r("descrizione"),
            "t_day": r("t_giorno"), "since": r("dal"),
        }),
        "rapporti": ("reports", {"vessel_id": r("nave_id"), "title": r("titolo"), "kind": r("tipo", _m(REPORT_KINDS)), "content": r("contenuto", _j(_walk)), "created_at": r("creato_il")}),
        "messaggi_bordo": ("vessel_messages", {"vessel_id": r("nave_id"), "subject": r("oggetto"), "body": r("testo"), "status": r("stato", _m(MESSAGE_STATUS)), "created_at": r("creato_il")}),
        "impostazioni": ("settings", {"key": r("chiave", _m(SETTINGS)), "value": r("valore"), "updated_at": r("aggiornata_il")}),
        "file_importati": ("imported_files", {
            "file_name": r("nome_file"), "source": r("origine", _m(FILE_SOURCES)), "fingerprint": r("impronta"), "content": r("contenuto", _j(_imported)),
            "status": r("stato", _m(FILE_STATUS)), "outcome": r("esito"), "measurements": r("misure"), "created_at": r("creato_il"),
        }),
        "chat": ("chats", {
            "title": r("titolo"), "is_main": r("principale"), "updated_at": r("aggiornata_il"),
            # The conversation state is short lived (24 hours) and tied to the old brain: it starts again
            "state": r("stato", lambda v: "{}"), "state_version": r("stato_versione"), "clear_epoch": r("epoca_pulizia"),
        }),
        "messaggi": ("messages", {
            "position": r("posizione"), "role": r("ruolo", _m(ROLES)), "text": r("testo"), "created_at": r("creato_il"), "sources": r("fonti", _j(_sources)),
            "cards": r("schede", _j(_cards)), "actions": r("azioni", _j(_message_actions)), "followups": r("seguiti"), "attachments": r("allegati", _j(_attachments)),
            "from_page": r("da"),
        }),
        "turni": ("turns", {
            "user_message_id": r("messaggio_utente_id"), "navi_message_id": r("messaggio_navi_id"), "started_at": r("iniziato_il"), "duration_ms": r("durata_ms"),
            "model": r("modello"), "model_calls": r("chiamate_modello"), "input_tokens": r("token_input"), "output_tokens": r("token_output"),
            "tools": r("strumenti", _j(_turn_tools)), "actions": r("azioni", _j(_turn_actions)), "outcome": r("esito", _m(TURN_OUTCOMES)), "error": r("errore"),
            "idempotency_key": r("chiave_idempotenza"),
        }),
        "azioni": ("actions", {
            "turn_id": r("turno_id"), "message_id": r("messaggio_id"), "kind": r("tipo", _m(TOOLS)), "status": r("stato", _m(ACTION_STATUS)),
            "ref_type": r("rif_tipo", _m(REF_TYPES)), "ref_id": r("rif_id", _m(SETTINGS)), "vessel_id": r("nave_id"), "label": r("etichetta"),
            "details": r("dettagli", _j(_details)), "created_at": r("creata_il"), "expires_at": r("scade_il"), "decided_at": r("decisa_il"),
            "decided_by": r("origine_decisione", _m(DECIDED_BY)), "result_code": r("esito_codice", _m(RESULT_CODES)), "result_detail": r("esito_dettaglio"),
            "operation_key": r("chiave_operazione"), "superseded_by": r("superata_da"),
        }),
        "ricordi": ("memories", {"vessel_id": r("nave_id"), "key": r("chiave", _m({"nome_utente": "user_name"})), "text": r("testo"), "created_at": r("creato_il")}),
        "preferenze": ("preferences", {"key": r("chiave"), "value": r("valore"), "updated_at": r("aggiornata_il")}),
    }


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def needs_migration(path: str | Path) -> bool:
    if not Path(path).is_file():
        return False
    conn = sqlite3.connect(path)
    try:
        t = _tables(conn)
    finally:
        conn.close()
    return "navi" in t and "vessels" not in t


def _backup(path: Path) -> Path:
    target = path.with_name(path.name + ".v1-italian.bak")
    n = 1
    while target.exists():
        target = path.with_name(f"{path.name}.v1-italian.{n}.bak")
        n += 1
    src, dst = sqlite3.connect(path), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    return target


def _copy(conn: sqlite3.Connection, old: str, new: str, columns: dict) -> None:
    from app.db import Base

    table = Base.metadata.tables[new]
    old_cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{old}")')]
    by_old = {old_name: (new_name, f) for new_name, (old_name, f) in columns.items()}
    pairs = []  # (old column, new column, converter)
    params = False  # action parameters are converted apart, because their shape depends on the kind of action
    for c in old_cols:
        if old == "azioni" and c == "parametri":
            params = True
            continue
        new_name, f = by_old.get(c, (c, None))
        if new_name not in table.columns:
            raise MigrationError(f"column {old}.{c} has no destination")
        pairs.append((c, new_name, f))
    names = ", ".join(f'"{p[1]}"' for p in pairs) + (', "params"' if params else "")
    select = ", ".join(f'"{p[0]}"' for p in pairs) + (', "parametri"' if params else "")
    kind = next(i for i, p in enumerate(pairs) if p[1] == "kind") if params else 0
    out = []
    for row in conn.execute(f'SELECT {select} FROM "{old}"').fetchall():
        values = [f(v) if f else v for v, (_, _n, f) in zip(row, pairs)]
        if params:
            values.append(json.dumps(_params(values[kind], json.loads(row[-1] or "{}")), ensure_ascii=False))
        out.append(values)
    conn.executemany(f'INSERT INTO "{new}" ({names}) VALUES ({", ".join("?" * (len(pairs) + params))})', out)


def migrate(path: str | Path) -> Path | None:
    """Upgrade a legacy database in place. Returns the backup path, or None when there was nothing to do."""
    if not needs_migration(path):
        return None
    from app import models  # noqa: F401 - registers the tables
    from app.db import Base

    path = Path(path)
    backup = _backup(path)
    logger.info("Upgrading the database to the English schema. Backup: %s", backup)
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("BEGIN IMMEDIATE")
        dialect = sqlite.dialect()
        for table in Base.metadata.sorted_tables:
            conn.execute(str(CreateTable(table).compile(dialect=dialect)))
            for index in table.indexes:
                conn.execute(str(CreateIndex(index).compile(dialect=dialect)))
        present = _tables(conn)
        plan = _plan()
        for old, (new, columns) in plan.items():
            if old not in present:
                continue
            _copy(conn, old, new, columns)
            before = conn.execute(f'SELECT COUNT(*) FROM "{old}"').fetchone()[0]
            after = conn.execute(f'SELECT COUNT(*) FROM "{new}"').fetchone()[0]
            if before != after:
                raise MigrationError(f"{old}: {before} rows before, {after} after")
        for old in reversed(list(plan)):
            conn.execute(f'DROP TABLE IF EXISTS "{old}"')
        if broken := conn.execute("PRAGMA foreign_key_check").fetchall():
            raise MigrationError(f"broken references after the upgrade: {broken[:5]}")
        conn.execute("INSERT INTO schema_version (version, applied_at) VALUES (?, ?)", (VERSION, datetime.now(timezone.utc).isoformat()))
        conn.execute("COMMIT")
    except Exception as exc:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise MigrationError(f"The database upgrade failed and nothing was changed. Your data is in {path}; a copy is in {backup}. Cause: {exc}") from exc
    finally:
        conn.close()
    return backup


def upgrade(path: str | Path) -> None:
    """Version 2 → 3 on an English database: add the new columns in place."""
    if not Path(path).is_file():
        return
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        t = _tables(conn)
        if "schema_version" not in t:
            return
        missing = [(table, col, kind) for table, col, kind in ADDED if table in t and col not in [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]]
        if not missing:
            return
        conn.execute("BEGIN IMMEDIATE")
        for table, col, kind in missing:
            conn.execute(f'ALTER TABLE "{table}" ADD COLUMN "{col}" {kind}')
        conn.execute("INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (?, ?)", (VERSION, datetime.now(timezone.utc).isoformat()))
        conn.execute("COMMIT")
    finally:
        conn.close()


def stamp(engine) -> None:
    """Record the schema version on a new database."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models import SchemaVersion

    with Session(engine) as db:
        if db.scalar(select(SchemaVersion.version).limit(1)) is None:
            db.add(SchemaVersion(version=VERSION, applied_at=datetime.now(timezone.utc).isoformat()))
            db.commit()
