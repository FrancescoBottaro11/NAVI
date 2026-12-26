"""Registro delle operazioni (come `toof_registro`): una riga per ogni chiamata a uno strumento di scrittura, anche quando non riesce.

- `rifiuto(codice, testo)`: come uno strumento dice di no, con un codice che resta interno;
- `classifica(risultato)`: riuscita, oppure perché no;
- `chiave_operazione(...)`: impronta della richiesta, per accorgersi dei doppioni.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app import models, tempo
from app.costanti import ESITI
from app.motore import turno

NON_ESEGUITA = "non_eseguita"
DETTAGLIO_ERRORE = "Lo strumento non ha funzionato: non ho salvato nulla."
# Chiave interna: la scrivono gli strumenti, la legge `classifica`, `esegui` la toglie prima di mandare il risultato al modello
CHIAVE_INTERNA = "_esito_codice"
DURATA_DOPPIONE = timedelta(hours=24)

_TESTI = {
    "non_trovato": "Non ho trovato quello che serviva.",
    "duplicato": "Risulta già fatto o già proposto.",
    "non_disponibile": "Questa funzione non è disponibile adesso.",
    "dati_mancanti": "Mancano dei dati.",
    "non_valido": "I dati non sono validi.",
    "errore": DETTAGLIO_ERRORE,
}


def nuovo_turno_id() -> str:
    return f"turno_{uuid.uuid4().hex[:12]}"


def rifiuto(codice: str, testo: str, **extra: Any) -> dict:
    if codice not in ESITI or codice == "ok":
        raise ValueError(f"codice non ammesso per un rifiuto: {codice!r}")
    return {"errore": testo, **extra, CHIAVE_INTERNA: codice}


def mancano(*campi: str, domanda: str, **extra: Any) -> dict:
    """Lo strumento non può procedere: dice che cosa manca e quale domanda fare."""
    return {"mancano": list(campi), "domanda": domanda, **extra, CHIAVE_INTERNA: "dati_mancanti"}


def senza_interni(risultato: Any) -> Any:
    if isinstance(risultato, dict) and CHIAVE_INTERNA in risultato:
        return {k: v for k, v in risultato.items() if k != CHIAVE_INTERNA}
    return risultato


@dataclass(frozen=True)
class Classificazione:
    riuscita: bool
    esito_codice: str
    dettaglio: str | None = None


def tronca(testo: str | None) -> str | None:
    if testo is None:
        return None
    t = " ".join(str(testo).split())
    return t[:500] or None


def classifica(risultato: Any) -> Classificazione:
    if not isinstance(risultato, dict):
        return Classificazione(False, "errore", DETTAGLIO_ERRORE)
    codice = risultato.get(CHIAVE_INTERNA)
    if codice is None and "mancano" in risultato:
        codice = "dati_mancanti"
    if codice is None and "errore" in risultato:
        codice = "non_valido"
    if codice and codice != "ok":
        testo = risultato.get("errore") or risultato.get("domanda") or _TESTI.get(codice, DETTAGLIO_ERRORE)
        return Classificazione(False, codice, tronca(testo))
    return Classificazione(True, "ok")


# ------------------------------------------------------------------------------------------------------------ chiave e doppioni


def _norm(v: Any) -> Any:
    if isinstance(v, str):
        return " ".join(unicodedata.normalize("NFC", v).casefold().split())
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in sorted(v.items()) if x is not None}
    if isinstance(v, (list, tuple)):
        return [_norm(x) for x in v]
    return v


# Gli argomenti che dicono «che cosa» si sta facendo: due richieste con gli stessi essenziali sono la stessa richiesta
ESSENZIALI: dict[str, tuple[str, ...]] = {
    "crea_intervento": ("nave_id", "titolo"),
    "prepara_messaggio": ("nave_id", "oggetto", "testo"),
    "crea_rapporto": ("nave_id", "tipo"),
    "ricorda": ("testo",),
    "aggiungi_misura": ("nave_id", "valori"),
    "importa_file": ("file_id",),
    "crea_nave": ("nome",),
}


def chiave_operazione(strumento: str, argomenti: dict) -> str:
    campi = ESSENZIALI.get(strumento)
    dati = {k: argomenti.get(k) for k in campi} if campi else dict(argomenti)
    testo = json.dumps([strumento, _norm(dati)], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(testo.encode()).hexdigest()


def gia_fatta_di_recente(db: Session, chat_id: str, chiave: str) -> models.Azione | None:
    """La stessa richiesta, già eseguita in questa chat nelle ultime 24 ore e non annullata."""
    soglia = tempo.ora_utc() - DURATA_DOPPIONE
    return (
        db.query(models.Azione)
        .filter(models.Azione.chat_id == chat_id, models.Azione.chiave_operazione == chiave,
                models.Azione.stato.in_(("eseguita", "confermata")), models.Azione.creata_il >= soglia)
        .order_by(models.Azione.creata_il.desc())
        .first()
    )


def scrivi_fallita(db: Session, *, user_id: str, chat_id: str, strumento: str, esito: Classificazione, chiave: str) -> models.Azione:
    """La riga di un tentativo che non è diventato un'azione."""
    ora = tempo.ora_utc()
    riga = models.Azione(
        id=f"az_{uuid.uuid4().hex[:12]}", chat_id=chat_id, user_id=user_id, turno_id=turno.turno_corrente(), tipo=strumento,
        parametri={}, stato=NON_ESEGUITA, etichetta="", creata_il=ora, decisa_il=ora, origine_decisione="sistema",
        esito_codice=esito.esito_codice, esito_dettaglio=esito.dettaglio, chiave_operazione=chiave,
    )
    db.add(riga)
    db.flush()
    return riga


def assegna_messaggio(db: Session, turno_id: str, messaggio_id: str) -> None:
    """Le righe del turno sanno quale messaggio le ha presentate."""
    db.query(models.Azione).filter(models.Azione.turno_id == turno_id, models.Azione.messaggio_id.is_(None)).update(
        {models.Azione.messaggio_id: messaggio_id}, synchronize_session=False)
