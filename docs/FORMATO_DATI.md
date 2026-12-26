# I file che Navi legge

CSV (virgola, punto e virgola, tabulazione) o Excel `.xlsx`, fino a 5 MB. Il modello da compilare si scarica dalla pagina **Dati**.

- **Una riga per misura**, con i nomi delle grandezze in cima, oppure **una colonna per misura** con i nomi a sinistra.
- I nomi possono essere in italiano o in inglese, come li scrivono a bordo: `Scav. air press.`, `Pmax cil 3`, `Exh. temp cyl 5`.
- L'unità va fra parentesi. Navi converte MPa, kg/cm², °F e barg. Senza unità usa quella della tabella.
- Prima di importare Navi mostra che cosa ha capito e quali colonne ha saltato, e aspetta il tuo ok.

| Grandezza | Unità |
|---|---|
| Data, ora, nave | |
| Carico | % |
| Potenza | kW |
| Giri del motore | giri/min |
| Consumo, oppure consumo specifico | kg/h, g/kWh |
| Potere calorifico (LCV) | kJ/kg |
| Temperatura dell'aria aspirata e dell'acqua del refrigerante | °C |
| Pressione ambiente | mbar |
| Pressione dell'aria di lavaggio (Pscav) | bar assoluti |
| Temperatura prima e dopo la turbina | °C |
| Giri della turbosoffiante | giri/min |
| Perdita di pressione nel refrigerante e nel filtro, contropressione | mmH₂O |
| Per ogni cilindro: Pmax, Pcomp, temperatura di scarico | bar, bar, °C |

Serve almeno il carico, oppure la potenza. Senza il consumo non si calcola lo spreco. Più valori ci sono, più la diagnosi è sicura: con poche grandezze Navi dice che cosa
manca invece di tirare a indovinare.

**Prova al banco.** Stesso formato, una riga per ogni carico (per esempio 50, 75, 100%). All'importazione si segna «prova al banco».

**Cartella osservata.** I file messi in `backend/data/in_arrivo` si leggono da soli. Se è chiaro di
quale nave sono, le misure entrano senza chiedere e il file passa in `letti`. Altrimenti passa in `da_controllare` e aspetta te nella
pagina Dati. Serve per collegare un programma di bordo che esporta file a intervalli regolari.
