"""La risposta di un turno ha due canali che non si sostituiscono (come `toof_risposta`):

- gli ESITI li scrive il server dal registro: conferme delle azioni riuscite e una riga per ogni tentativo fallito;
- il TESTO lo scrive il modello e si conserva, tranne quando il registro lo smentisce (dice «ho creato…» e non è stato creato nulla).
"""

from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from app import models
from app.motore import registro, turno

# Un tentativo respinto perché manca un dato è una domanda, non un fallimento
_NON_MOSTRATI = frozenset({"dati_mancanti", "duplicato"})

COSA = {
    "crea_intervento": "creare l'intervento", "aggiorna_intervento": "aggiornare l'intervento", "elimina_intervento": "eliminare l'intervento",
    "segna_diagnosi": "aggiornare la diagnosi", "imposta_prezzo": "cambiare il prezzo", "crea_rapporto": "creare il rapporto",
    "prepara_messaggio": "preparare il messaggio per la nave", "ricorda": "salvare il ricordo", "dimentica": "dimenticare il ricordo",
    "ottimizza_regolazioni": "calcolare le regolazioni", "applica_regolazione": "preparare la regolazione", "aggiungi_misura": "aggiungere la misura",
    "importa_file": "importare il file", "crea_nave": "aggiungere la nave", "modifica_nave": "modificare la nave", "elimina_nave": "eliminare la nave",
    "decidi_proposta": "decidere la proposta", "annulla_azione": "annullare l'azione",
}

MSG_NESSUNA_OPERAZIONE = "Non ho fatto nulla: dimmi che cosa vuoi e per quale nave."


def fallimenti_del_turno(db: Session, chat_id: str) -> list[models.Azione]:
    turno_id = turno.turno_corrente()
    if not turno_id or not chat_id:
        return []
    righe = (
        db.query(models.Azione)
        .filter(models.Azione.chat_id == chat_id, models.Azione.turno_id == turno_id, models.Azione.stato == registro.NON_ESEGUITA)
        .order_by(models.Azione.creata_il).all()
    )
    return [r for r in righe if r.esito_codice not in _NON_MOSTRATI]


def riga_fallimento(riga: models.Azione) -> str:
    cosa = COSA.get(riga.tipo) or riga.tipo.replace("_", " ")
    motivo = (riga.esito_dettaglio or "").strip()
    return f"Non sono riuscito a {cosa}. {motivo}".strip() if motivo else f"Non sono riuscito a {cosa}: non ho salvato nulla."


def esiti_per_messaggi(db: Session, messaggi_ids: list[str]) -> dict[str, list[dict]]:
    """Per ogni messaggio, le operazioni del suo turno che il server non ha eseguito."""
    if not messaggi_ids:
        return {}
    righe = (
        db.query(models.Azione)
        .filter(models.Azione.messaggio_id.in_(messaggi_ids), models.Azione.stato == registro.NON_ESEGUITA)
        .order_by(models.Azione.creata_il).all()
    )
    out: dict[str, list[dict]] = {}
    for r in righe:
        if r.esito_codice not in _NON_MOSTRATI:
            out.setdefault(r.messaggio_id, []).append({"azione_id": r.id, "tipo": r.tipo, "testo": riga_fallimento(r)})
    return out


# ------------------------------------------------------------------------------------------------------------ controlli sul testo


def _normalizza(testo: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", (testo or "").lower()).split())


NOTA_DOMANDA_RIPETUTA = (
    "NOTA DEL SERVER: stai rifacendo la stessa domanda del tuo messaggio precedente, ma la persona ha appena risposto. Usa ciò che ha scritto "
    "(e gli strumenti di lettura, se serve) per procedere; se non basta, di' esattamente che cosa manca con parole diverse."
)
NOTA_CERCA_PRIMA = (
    "NOTA DEL SERVER: stai chiedendo qualcosa senza aver guardato i dati. Prima usa gli strumenti di lettura (stato_flotta, leggi_nave, "
    "diagnostica…); chiedi alla persona solo ciò che i dati non possono dirti."
)


def domanda_ripetuta(testo: str, history: list[dict] | None) -> bool:
    if "?" not in (testo or ""):
        return False
    ultimo = next((m for m in reversed(history or []) if m.get("ruolo") != "utente"), None)
    return ultimo is not None and bool(_normalizza(testo)) and _normalizza(ultimo.get("testo") or "") == _normalizza(testo)


def domanda_evitabile(testo: str, strumenti_chiamati: int) -> bool:
    """Una risposta che è solo una domanda, senza aver letto nulla."""
    t = (testo or "").strip()
    return strumenti_chiamati == 0 and t.endswith("?") and len(t) < 240


_RX_DICHIARA = re.compile(
    r"\b(?:ho|abbiamo)\s+(?:già\s+|appena\s+|subito\s+)?(?:creat|aggiunt|programmat|eliminat|cancellat|tolt|spostat|modificat|aggiornat|impostat|salvat|registrat|"
    r"importat|applicat|preparat|segnat|annullat|inviat|mandat|spedit)[oaie]\b",
    re.IGNORECASE,
)
_RX_FATTO = re.compile(r"^\W*(?:ok[,.]?\s+)?(?:tutto\s+)?(?:fatto|eseguito|completato)\b[\s.!]*$", re.IGNORECASE)


def dichiara_senza_aver_fatto(testo: str, *, azioni_nel_turno: bool, scritture_riuscite: bool) -> bool:
    """Il testo dice di aver agito, ma nel turno il registro non ha nessuna scrittura riuscita."""
    if azioni_nel_turno or scritture_riuscite:
        return False
    return bool(_RX_DICHIARA.search(testo or "") or _RX_FATTO.match(testo or ""))


# Numeri con unità tecniche scritti dal modello: devono venire da uno strumento o dal messaggio, mai dalla memoria del modello
_RX_NUMERO_UNITA = re.compile(r"(?<![\w,.])([-+−]?\d{1,3}(?:[.\s]\d{3})+(?:,\d+)?|[-+−]?\d+(?:[.,]\d+)?)\s*(g/kWh|bar|°C|gradi|kW|giri|t/giorno|tonnellate|dollari|\$|€|euro|%)", re.IGNORECASE)
_RX_NUMERO = re.compile(r"-?\d+(?:\.\d+)?")


def _valore(testo: str) -> float | None:
    t = testo.replace("−", "-").replace(" ", "").lstrip("+")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return abs(float(t))
    except ValueError:
        return None


def numeri_non_letti(testo: str, materiali: list[str]) -> list[str]:
    """I numeri con unità del testo che non compaiono (nemmeno arrotondati) nei risultati degli strumenti né nel messaggio."""
    noti = {abs(float(n)) for m in materiali for n in _RX_NUMERO.findall(m.replace(",", "."))}
    fuori = []
    for grezzo, unita in _RX_NUMERO_UNITA.findall(testo or ""):
        v = _valore(grezzo)
        if v is None or v <= 1:
            continue
        # «circa 1.200 dollari» per 1.187 va bene; 1.900 no
        if not any(abs(v - n) <= max(0.03 * v, 0.6) or abs(v - n * 100) <= max(0.03 * v, 0.6) for n in noti):
            fuori.append(f"{grezzo} {unita}".strip())
    return fuori


def nota_numeri(fuori: list[str]) -> str:
    return (
        "NOTA DEL SERVER: questi numeri non vengono da nessuno strumento che hai usato: " + ", ".join(fuori) + ". Riscrivi la risposta solo con "
        "i numeri letti dagli strumenti, oppure leggili adesso con lo strumento giusto."
    )


def materiale(risultato) -> str:
    return json.dumps(risultato, ensure_ascii=False, default=str)
