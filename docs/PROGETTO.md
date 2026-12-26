# Navi: il progetto

Navi legge i dati dei motori delle navi, spiega in parole semplici perché un motore consuma troppo, e consiglia le regolazioni che
fanno risparmiare carburante. Si usa da una chat: chiedi una cosa e Navi la fa, con lo stesso motore di Toof.

Questo file fissa le decisioni. Le formule e i numeri con la loro fonte stanno in `FONTI.md`, la spiegazione per chi non sa niente di
navi in `CAPIRE_LE_NAVI.md` (e nella pagina «Capire le navi»), il formato dei file da importare in `FORMATO_DATI.md`.

## 1. Il giro completo

1. **Arriva una misura** (file del bordo, inserimento a mano, cartella osservata): carico, giri, pressioni, temperature, consumo.
2. **Si riporta alle condizioni ISO**, cioè si toglie l'effetto dell'aria calda, dell'acqua calda e del carburante diverso.
3. **Si confronta con la prova al banco**, cioè con il motore da nuovo allo stesso carico.
4. **Diagnosi**: gli scostamenti si leggono tutti insieme e si cerca la causa (o le cause) che li spiega meglio, con la sua probabilità.
5. **Costo**: g/kWh in più → tonnellate → dollari al giorno, più il costo della CO₂.
6. **Rimedio**: un intervento da programmare, oppure una regolazione trovata dall'ottimizzatore bayesiano con i limiti del motore.
7. **Approvazione** di una persona. Navi non tocca mai un motore: prepara la scheda di regolazione per il direttore di macchina.
8. **Verifica**: alla misura dopo si vede se il risparmio promesso è arrivato davvero, e finisce nel conto dei risparmi.

## 2. Che cosa viene da Toof

| Pezzo di Toof | In Navi | Che cosa fa |
|---|---|---|
| `toof_agente` | `motore/agente.py` | ciclo: massimo 8 giri, 90 s, controlli dopo la risposta |
| `toof_strumenti`, `toof_scritture` | `motore/strumenti.py`, `motore/scritture.py` | catalogo degli strumenti, `esegui` con savepoint |
| `toof_azioni.POLITICA` | `motore/azioni.py` | tabella unica: subito con «Annulla», oppure «Conferma» |
| `toof_registro` | `motore/registro.py` | una riga per ogni scrittura, chiave contro i doppioni |
| `toof_precondizioni` | dentro `motore/azioni.py` e `tipi_azione.py` | alla conferma si ricontrolla che nulla sia cambiato |
| `toof_risposta` | `motore/risposta.py` | due canali: gli esiti li scrive il server, il testo lo scrive il modello |
| `toof_stato`, `toof_ricordi`, `toof_contesto`, `toof_capacita`, `toof_traccia`, `turno` | stesso nome in `motore/` | nave in discussione, memoria, pagina aperta, permessi, traccia, transazione unica |
| `llm.get_llm()` | `motore/llm.py` | sceglie il modello: `locale` (senza chiavi), `openai`, `anthropic` |

La differenza: Toof senza chiavi risponde «Non trovo» quasi a tutto. Navi ha un **cervello locale** (`cervello/`) che sta dietro alla
stessa interfaccia del modello, `complete_with_tools`. Legge lo stesso ingresso, chiama gli stessi strumenti e scrive la risposta con i
risultati. Quando arriveranno le chiavi si cambia una riga in `.env` e il resto non si tocca.

## 3. Struttura

```
backend/app/
  motore/     il motore di Toof portato su Navi
  cervello/   il cervello locale, senza chiavi
  tecnica/    ISO, curve, diagnosi, costi, simulatore, ottimizzatore bayesiano
  servizi/    importazione dei file, cartella osservata, regolazioni, rapporti
  dati/       flotta dimostrativa, glossario, schede dei guasti
  routers/    API sotto /api/v1
frontend/src/ Next.js, React, Tailwind
scripts/      avvio locale con un comando (Windows, macOS, Linux)
```

## 4. Dati

`Nave` 1—1 `Motore` (prova al banco, limiti, regolazioni attuali) 1—N `Misura` (valori, cilindri, turbo, ambiente) 1—N `Diagnosi`.
`RapportoGiornaliero` (velocità, miglia, tonnellate), `Intervento`, `Ottimizzazione` (prove, consigliata, vincoli), `Rapporto`,
`MessaggioBordo`, `Impostazione` (prezzi, CO₂). Dal motore di Toof: `Chat`, `Messaggio`, `Turno`, `Azione`, `Ricordo`, `Preferenza`.

Unità interne: kW, giri/min, bar assoluti, °C, g/kWh, t/giorno, USD. In ingresso si accettano anche MPa, kg/cm², °F, barg.

## 5. Strumenti della chat

Lettura: `stato_flotta`, `leggi_nave`, `diagnostica`, `leggi_cilindri`, `andamento`, `curva_motore`, `confronta_navi`,
`calcola_risparmio`, `simula_regolazione`, `leggi_misure`, `leggi_interventi`, `leggi_ottimizzazioni`, `leggi_impostazioni`,
`cerca_conoscenza`, `leggi_ricordi`, `leggi_rapporti`, `storico_azioni`, `riepilogo_oggi`, `apri_pagina`.

Scrittura:

| Strumento | Politica |
|---|---|
| `ottimizza_regolazioni` | subito, è solo un calcolo salvato |
| `crea_intervento`, `aggiorna_intervento`, `segna_diagnosi`, `imposta_prezzo`, `crea_rapporto`, `prepara_messaggio`, `ricorda` | subito, con «Annulla» per 24 ore |
| `applica_regolazione`, `aggiungi_misura`, `importa_file`, `crea_nave`, `modifica_nave`, `elimina_nave`, `elimina_intervento`, `dimentica` | «Conferma» |
| `decidi_proposta`, `annulla_azione` | decidono azioni già presentate |

## 6. Flotta dimostrativa

Otto navi con i nomi della rosa dei venti. Navi e dati sono inventati, i tipi di motore sono realistici. Ognuna mostra una capacità:

| Nave | Storia |
|---|---|
| Libeccio | refrigerante dell'aria sporco: il motore che spreca di più |
| Scirocco | iniezione in ritardo su tutti i cilindri: si corregge con una regolazione |
| Maestrale | un iniettore consumato sul cilindro 4 |
| Tramontana | turbina della turbosoffiante sporca |
| Grecale | il motore sta bene, è la carena sporca: costa più di tutti i guasti messi insieme |
| Levante | in ordine, con un risparmio già verificato |
| Ostro | motore più vecchio, fasce consumate su due cilindri |
| Ponente | un sensore sbagliato: qui Navi dice di non fidarsi del dato |

## 7. Aspetto: la carta nautica

L'interfaccia prende colori e segni dalle carte nautiche vere: terra color sabbia, acqua chiara celeste, inchiostro nero, e il
**magenta**, che sulle carte è il colore delle annotazioni. Regola: **quello che scrive o suggerisce Navi è in magenta**. Il tema scuro è
quello notturno delle carte elettroniche di bordo.

- Marchio: il disco di Plimsoll, il segno sul fianco delle navi che dice fin dove si può caricare in sicurezza. Il limite sicuro è
  anche l'idea dell'ottimizzatore. La mascotte è il disco che galleggia, con gli occhi sopra la linea d'acqua.
- Firma visiva: la **carta del motore**. Il consumo al variare delle regolazioni è disegnato come un fondale, le zone oltre i limiti
  sono secche, le prove sono la rotta, il consiglio è il porto.
- Rosso-arancio solo per lo spreco e i guasti, verde per il risparmio, sabbia per «serve il tuo ok».
