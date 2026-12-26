"""Il ciclo dell'agente (come `toof_agente`): al massimo 8 giri e 90 secondi, 40 secondi per chiamata.

Il server non manda al modello l'elenco delle navi né i dati: il modello li chiede con gli strumenti. Le scritture passano dalla tabella
delle politiche (`tipi_azione.TIPI`): subito con «Annulla», oppure in attesa di un «sì».
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app import tempo
from app.errors import ErroreModello, RispostaMalformata, e_temporaneo
from app.motore import azioni, capacita, ricordi, risposta as risposta_svc, stato as stato_svc, strumenti, traccia
from app.motore.contesto import ContestoValido
from app.motore.llm import RispostaNavi, get_llm
from app.motore.prompt import prompt_di_sistema

logger = logging.getLogger(__name__)

MAX_GIRI = 8
MAX_SECONDI = 90.0
MAX_SECONDI_CHIAMATA = 40.0
PAUSE_NUOVI_TENTATIVI = (1.0, 3.0)
MIN_SECONDI_NUOVO_TENTATIVO = 15.0

NOTA_ULTIMO_GIRO = (
    "NOTA DEL SERVER: è l'ultimo giro, non puoi più usare strumenti. Rispondi ora con ciò che hai già letto e fatto, e di' chiaramente che "
    "cosa non hai completato."
)
MSG_TROPPO_LUNGO = "Ci sto mettendo troppo e mi fermo qui. Riprova con una richiesta più precisa, per esempio con il nome della nave."
MSG_FERMATO = "Mi sono fermato qui: oltre a quello che vedi sopra, il resto non l'ho completato."


@dataclass
class RispostaTurno:
    testo: str
    azioni: list[dict] = field(default_factory=list)
    schede: list[dict] = field(default_factory=list)
    fonti: list[dict] = field(default_factory=list)
    seguiti: list[str] = field(default_factory=list)


def _passo_modello(llm, *, inizio: float, **richiesta):
    """Una chiamata al modello con nuovi tentativi sugli errori temporanei, entro il tempo del turno. Riprovare non duplica nulla: gli
    strumenti si eseguono qui, fra una chiamata e l'altra."""
    tentativo, rifatta = 0, False
    while True:
        rimasto = MAX_SECONDI - (time.monotonic() - inizio)
        try:
            return llm.complete_with_tools(timeout=min(MAX_SECONDI_CHIAMATA, max(rimasto, 1.0)), **richiesta)
        except RispostaMalformata:
            if rifatta or MAX_SECONDI - (time.monotonic() - inizio) < MIN_SECONDI_NUOVO_TENTATIVO:
                raise
            rifatta = True
            traccia.registra_strumento("risposta_malformata", 0, "ok", "nuovo tentativo")
        except ErroreModello as exc:
            if not e_temporaneo(exc) or tentativo >= len(PAUSE_NUOVI_TENTATIVI):
                raise
            pausa = PAUSE_NUOVI_TENTATIVI[tentativo]
            if MAX_SECONDI - (time.monotonic() - inizio) - pausa < MIN_SECONDI_NUOVO_TENTATIVO:
                raise
            tentativo += 1
            traccia.registra_strumento("nuovo_tentativo_modello", 0, "ok", exc.codice)
            time.sleep(pausa)


def _componi(c: strumenti.ContestoAgente, r: RispostaNavi, scritture_riuscite: bool, scrive_dai_risultati: bool = False) -> RispostaTurno:
    """Gli esiti dal registro, il testo dal modello. Il testo si sostituisce solo quando il registro lo smentisce."""
    testo = (r.testo or "").strip()
    fallimenti = risposta_svc.fallimenti_del_turno(c.db, c.chat_id)
    if risposta_svc.dichiara_senza_aver_fatto(testo, azioni_nel_turno=bool(c.azioni), scritture_riuscite=scritture_riuscite):
        traccia.registra_strumento("dichiarazione_falsa", 0, "errore")
        testo = "" if fallimenti else risposta_svc.MSG_NESSUNA_OPERAZIONE
    parti = [x for x in c.conferme if x and x not in testo]
    if testo:
        parti.append(testo)
    if not scrive_dai_risultati or not testo:  # il cervello locale il motivo del rifiuto lo ha già scritto
        parti += [risposta_svc.riga_fallimento(f) for f in fallimenti if risposta_svc.riga_fallimento(f) not in testo]
    return RispostaTurno(
        testo="\n\n".join(parti) or "Non ho trovato niente da dirti su questo. Prova a chiedermelo in un altro modo.",
        azioni=list(c.azioni), schede=list(c.schede), fonti=list(c.fonti), seguiti=[s for s in r.seguiti if s][:4],
    )


def _fine_anticipata(c: strumenti.ContestoAgente) -> RispostaTurno:
    if not c.azioni and not c.schede:
        return RispostaTurno(testo=MSG_TROPPO_LUNGO)
    return RispostaTurno(testo="\n\n".join([x for x in c.conferme if x] + [MSG_FERMATO]), azioni=list(c.azioni), schede=list(c.schede), fonti=list(c.fonti))


def rispondi(
    db: Session, *, user_id: str, chat_id: str, messaggio: str, history: list[dict], stato: dict, allegati: list[dict] | None = None,
    contesto: ContestoValido | None = None,
) -> RispostaTurno:
    llm = get_llm()
    c = strumenti.ContestoAgente(db=db, user_id=user_id, chat_id=chat_id, messaggio=messaggio, history=history, stato=stato, contesto=contesto,
                                 allegati=allegati or [])
    if contesto is not None and contesto.nave is not None:
        stato_svc.imposta_nave(stato, contesto.nave.id, contesto.nave.nome)
    definizioni = strumenti.definizioni()
    ingresso = {
        "messaggio": messaggio,
        "capacita": capacita.per_il_modello(definizioni, llm.nome),
        "adesso": tempo.adesso(),
        "cronologia": history,
        "stato_conversazione": stato_svc.per_il_modello(stato),
        "ricordi": ricordi.per_il_contesto(db, user_id),
        "nome_persona": ricordi.nome_utente(db, user_id) or None,
        "contesto_pagina": contesto.per_il_modello() if contesto is not None else None,
        "navi_nominate": strumenti.navi_nominate(db, messaggio),
        # Proposte che un «sì»/«no» a parole può decidere e ultime azioni, lette dal registro
        "proposte_attive": [
            {"azione_id": r.id, "tipo": r.tipo, "descrizione": r.etichetta, "nave_id": r.nave_id} for r in azioni.proposte_attive(db, chat_id, user_id)
        ],
        "azioni_recenti": azioni.recenti_della_chat(db, chat_id, user_id),
        "allegati": allegati or [],
    }
    items: list = [{"tipo": "utente", "testo": json.dumps(ingresso, ensure_ascii=False, default=str)}]
    materiali = [messaggio, *[m.get("testo") or "" for m in history]]
    corretto: set[str] = set()  # ogni controllo dopo la risposta si fa una volta sola per turno
    chiamate = 0
    scritture_riuscite = False
    inizio = time.monotonic()

    def correggi(chiave: str, r: RispostaNavi, nota: str, grezzo: list) -> None:
        corretto.add(chiave)
        traccia.registra_strumento(chiave, 0, "corretta")
        items.extend(grezzo or [{"tipo": "modello", "testo": r.testo}])  # la storia si allunga soltanto, non si riscrive
        items.append({"tipo": "utente", "testo": nota})

    for giro in range(MAX_GIRI):
        if MAX_SECONDI - (time.monotonic() - inizio) <= 0:
            return _fine_anticipata(c)
        ultimo = giro == MAX_GIRI - 1
        if ultimo:
            items.append({"tipo": "utente", "testo": NOTA_ULTIMO_GIRO})
            corretto |= {"domanda_evitabile", "domanda_ripetuta", "numeri_non_letti"}
        passo = _passo_modello(llm, inizio=inizio, system=prompt_di_sistema(), input_items=items, strumenti=definizioni, solo_risposta=ultimo)
        if passo.risposta is not None:
            r = passo.risposta
            if not llm.scrive_dai_risultati:  # controlli per un modello vero: il cervello locale scrive solo dai risultati
                if "domanda_evitabile" not in corretto and risposta_svc.domanda_evitabile(r.testo, chiamate):
                    correggi("domanda_evitabile", r, risposta_svc.NOTA_CERCA_PRIMA, passo.grezzo)
                    continue
                if "domanda_ripetuta" not in corretto and risposta_svc.domanda_ripetuta(r.testo, history):
                    correggi("domanda_ripetuta", r, risposta_svc.NOTA_DOMANDA_RIPETUTA, passo.grezzo)
                    continue
                fuori = [] if "numeri_non_letti" in corretto else risposta_svc.numeri_non_letti(r.testo, materiali)
                if fuori:
                    correggi("numeri_non_letti", r, risposta_svc.nota_numeri(fuori), passo.grezzo)
                    continue
            stato["cervello"] = r.memoria
            return _componi(c, r, scritture_riuscite, llm.scrive_dai_risultati)
        items.extend(passo.grezzo)
        for ch in passo.chiamate:
            chiamate += 1
            risultato = strumenti.esegui(c, ch.nome, ch.argomenti)
            if ch.nome in strumenti.SCRITTURE and isinstance(risultato, dict) and "errore" not in risultato and "mancano" not in risultato:
                scritture_riuscite = True
            testo = risposta_svc.materiale(risultato)
            materiali.append(testo)
            items.append({"tipo": "risultato", "id": ch.id, "nome": ch.nome, "output": testo})
    return _fine_anticipata(c)
