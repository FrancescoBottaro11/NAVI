"""Quello che i due fornitori hanno in comune: la forma della risposta finale e come la si legge."""

from __future__ import annotations

from pydantic import ValidationError

from app.errors import ErroreModello, RispostaMalformata
from app.motore.llm import RispostaNavi

SCHEMA_RISPOSTA = {
    "type": "object", "additionalProperties": False, "required": ["testo", "seguiti", "operazioni_non_eseguite"],
    "properties": {
        "testo": {"type": "string", "description": "La risposta per la persona, in Markdown semplice."},
        "seguiti": {"type": "array", "items": {"type": "string"}, "description": "Da zero a tre frasi brevi che la persona potrebbe dire dopo."},
        "operazioni_non_eseguite": {
            "type": "array", "description": "Quello che è stato chiesto e non è stato fatto perché mancava un dato.",
            "items": {"type": "object", "additionalProperties": False, "required": ["tipo", "manca"], "properties": {"tipo": {"type": "string"}, "manca": {"type": "string"}}},
        },
    },
}


def leggi_risposta(testo: str) -> RispostaNavi:
    try:
        r = RispostaNavi.model_validate_json(testo)
    except ValidationError as exc:
        raise RispostaMalformata(502, "risposta_non_valida", "Il modello ha risposto in un modo che non riesco a leggere. Riprova.", type(exc).__name__) from None
    r.memoria = None
    return r


def errore(codice: str, causa: str) -> ErroreModello:
    stato, testo = {
        "chiave_non_valida": (503, "La chiave del modello non è valida. Controllala in backend/.env."),
        "modello_non_trovato": (503, "Il modello scelto non esiste o la tua chiave non può usarlo. Controlla backend/.env."),
        "limite_richieste": (503, "Il modello ha ricevuto troppe richieste. Riprova tra poco."),
        "sovraccarico": (503, "Il modello in questo momento non risponde. Riprova tra poco."),
        "tempo_scaduto": (504, "Il modello ci ha messo troppo. Riprova."),
        "rete": (503, "Non riesco a raggiungere il modello. Controlla la connessione."),
        "richiesta_rifiutata": (502, "Il modello non ha accettato la richiesta."),
        "rifiuto": (422, "Il modello ha preferito non rispondere a questa richiesta. Prova a riscriverla."),
    }[codice]
    return ErroreModello(stato, codice, testo, causa)
