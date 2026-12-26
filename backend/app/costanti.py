"""Valori ammessi delle colonne del registro delle azioni. Una sola fonte per backend, schemi e test."""

STATI = (
    "in_attesa", "in_esecuzione", "eseguita", "confermata", "annullata", "rifiutata", "scaduta", "superata", "errore",
    # una scrittura respinta dal server o fallita, mai diventata un'azione
    "non_eseguita",
)
ESITI = ("ok", "cambiato", "non_trovato", "duplicato", "non_disponibile", "non_valido", "dati_mancanti", "errore", "scaduta", "superata")
ORIGINI = ("pulsante", "testo", "sistema")

STATI_DIAGNOSI = ("aperta", "in_lavorazione", "risolta", "ignorata")
STATI_INTERVENTO = ("da_fare", "in_corso", "fatto")
PRIORITA = ("alta", "media", "bassa")
LUOGHI = ("in mare", "in porto", "in bacino")
