# Navi

Navi legge i dati dei motori delle navi, spiega in parole semplici perché un motore consuma troppo e propone le regolazioni che fanno
risparmiare carburante. Si usa da una chat: chiedi una cosa e Navi la fa. Le cose delicate le prepara e aspetta il tuo sì.

Funziona tutto sul tuo computer, senza chiavi e senza account. Dentro ci sono già otto navi inventate per provarlo.

## Provarlo

Servono [Python](https://www.python.org/downloads/) da 3.11 a 3.14 e [Node.js](https://nodejs.org/) 20.9 o più recente.

**Windows:** doppio clic su `avvia.cmd`. Se Python o Node.js mancano, si offre di installarli.

**macOS:** doppio clic su `avvia.command`.

**Linux:**

```bash
./avvia.sh
```

La prima volta installa quello che serve (qualche minuto, con internet). Poi apre da solo <http://localhost:3100>.
Per fermarlo premi Ctrl+C o chiudi la finestra. I dati restano in `backend/data/navi.db`.

## Cosa chiedere

- «Com'è messa la flotta?»
- «Perché la Libeccio consuma troppo?» e poi «sì» per creare l'intervento
- «Ottimizza la Scirocco», poi «sì» per applicare la regolazione
- «E se alzo la pressione massima di 12 bar sulla Scirocco?»
- «Mostrami i cilindri della Ostro»
- «Posso fidarmi dei dati della Ponente?»
- «Il VLSFO costa 700 dollari»
- «Annulla»

Puoi anche trascinare in chat un file CSV o Excel con le misure. Nella pagina Dati c'è un file di prova da scaricare.
Per tornare al primo giorno: Impostazioni, «Ricomincia la prova».

## Accendere un modello vero, più avanti

Senza chiavi risponde il cervello locale: capisce le richieste sui motori, ma non regge una conversazione libera. Con una chiave la stessa
chat, con gli stessi strumenti e le stesse conferme, passa a OpenAI o Anthropic:

1. copia `backend/.env.example` in `backend/.env`
2. scrivi `PROVIDER_MODE=openai` oppure `PROVIDER_MODE=anthropic`, e la chiave
3. riavvia Navi: i pacchetti che mancano si installano da soli

Da quel momento le domande e i dati che servono alla risposta escono dal computer verso il fornitore scelto, e si pagano. Il collegamento è
provato solo con risposte finte: la prima prova con una chiave vera è da fare.

## Prima di usarlo su una nave vera

- Navi non comanda nessun motore. Prepara la regolazione, a bordo decide il direttore di macchina.
- Le curve dei motori dimostrativi sono inventate. Per una nave vera si carica la sua prova al banco.
- Quanto pesa ogni guasto sui valori è in buona parte una stima tecnica: va tarata su misure vere e sui manuali del costruttore.
  Che cosa è documentato e che cosa è stimato sta in [docs/FONTI.md](docs/FONTI.md).
- Chi apre il programma vede tutto: non c'è accesso con password, e risponde solo a questo computer.

## Documenti

- [docs/CAPIRE_LE_NAVI.md](docs/CAPIRE_LE_NAVI.md): come funziona un motore navale, per chi parte da zero
- [docs/FORMATO_DATI.md](docs/FORMATO_DATI.md): i file che Navi sa leggere
- [docs/PROGETTO.md](docs/PROGETTO.md): com'è fatto e che cosa viene da Toof
- [docs/FONTI.md](docs/FONTI.md): da dove vengono numeri e regole
