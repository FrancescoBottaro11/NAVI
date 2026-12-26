"""Stato della conversazione (come `toof_stato`). Lo scrive SOLO il server: la nave di cui si parla, le cose appena toccate e quello che il
cervello locale deve ricordare al messaggio dopo. Mai valori tecnici: quelli si rileggono sempre dal database."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from app import models, tempo

logger = logging.getLogger(__name__)

MAX_ENTITA = 10
DURATA = timedelta(hours=24)
TENTATIVI = 3


def vuoto() -> dict:
    return {"nave": None, "entita": [], "cervello": None, "aggiornato_il": None}


def _fresco(quando: str | None) -> bool:
    try:
        return quando is not None and datetime.fromisoformat(quando) >= tempo.ora_utc() - DURATA
    except ValueError:
        return False


def leggi(chat: models.Chat) -> dict:
    """Copia dello stato salvato. Ciò che ha più di 24 ore non vale più: meglio chiedere che agire sulla nave sbagliata."""
    grezzo = chat.stato if isinstance(chat.stato, dict) else {}
    stato = vuoto()
    if not _fresco(grezzo.get("aggiornato_il")):
        return stato
    nave = grezzo.get("nave")
    if isinstance(nave, dict) and nave.get("id"):
        stato["nave"] = {"id": nave["id"], "nome": nave.get("nome", "")}
    stato["entita"] = [e for e in (grezzo.get("entita") or []) if isinstance(e, dict) and e.get("tipo") and e.get("id")][-MAX_ENTITA:]
    stato["cervello"] = grezzo.get("cervello") if isinstance(grezzo.get("cervello"), dict) else None
    stato["aggiornato_il"] = grezzo.get("aggiornato_il")
    return stato


def imposta_nave(stato: dict, nave_id: str, nome: str) -> None:
    stato["nave"] = {"id": nave_id, "nome": nome}


def aggiungi_entita(stato: dict, tipo: str, id_: str, etichetta: str) -> None:
    """Una cosa appena creata o citata («l'intervento sul refrigerante»), per capire «spostalo» o «cancellalo»."""
    voci = [e for e in stato.get("entita") or [] if not (e["tipo"] == tipo and e["id"] == id_)]
    voci.append({"tipo": tipo, "id": id_, "etichetta": etichetta[:160]})
    stato["entita"] = voci[-MAX_ENTITA:]


def salva(db: Session, chat: models.Chat, stato: dict, versione_letta: int) -> bool:
    """Scrittura condizionata: se nel frattempo lo stato è cambiato («Pulisci chat») non si sovrascrive."""
    documento = {**stato, "aggiornato_il": tempo.ora_utc().isoformat()}
    esito = db.execute(
        update(models.Chat).where(models.Chat.id == chat.id, models.Chat.stato_versione == versione_letta)
        .values(stato=documento, stato_versione=versione_letta + 1)
    )
    if esito.rowcount != 1:
        logger.warning("Stato della chat %s non salvato: è cambiato durante il turno", chat.id)
        return False
    db.refresh(chat, ["stato", "stato_versione"])
    return True


def azzera(chat: models.Chat) -> None:
    chat.stato = vuoto()
    chat.stato_versione = int(chat.stato_versione or 0) + 1


def per_il_modello(stato: dict) -> dict:
    return {"nave_in_discussione": stato.get("nave"), "cose_recenti": stato.get("entita") or [], "cervello": stato.get("cervello")}
