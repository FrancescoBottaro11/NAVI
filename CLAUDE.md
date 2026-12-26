# Navi: note per chi ci lavora

Leggi prima `docs/PROGETTO.md`. Interfaccia, codice e documenti sono in italiano.

## Comandi

```bash
python scripts/avvia.py --senza-browser                 # tutto acceso: API 8100, interfaccia 3100
cd backend && python -m pytest -q -n auto               # prove, circa 15 s (requirements-dev.txt)
cd frontend && npx tsc --noEmit && npm run build
```

`BACKEND_ORIGIN` si fissa quando si costruisce l'interfaccia, non quando parte.

## Regole

- Deve girare su Python 3.11: niente virgolette uguali annidate nelle f-string.
- Il motore della chat (`backend/app/motore`) viene da Toof. Una scrittura nuova = uno strumento in `scritture.py`, il suo tipo in
  `tipi_azione.py` con «Annulla» o «Conferma», una prova.
- Il testo non dice mai che una cosa è fatta: gli esiti li scrive il server.
- Navi non applica niente a un motore vero, e nelle risposte non lo lascia intendere.
- Un numero tecnico nuovo va in `docs/FONTI.md` con la fonte, oppure segnato come stima.
- I nomi e i dati delle navi dimostrative sono inventati. Mai dati di navi o persone reali nel repository.
- Mai leggere o stampare `backend/.env`. Le prove non chiamano servizi a pagamento.
- Colori: magenta per ciò che dice Navi, sabbia per «serve il tuo ok», rosso-arancio per sprechi e guasti, sempre con un'etichetta.
