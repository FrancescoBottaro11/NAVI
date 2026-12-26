# Capire le navi, partendo da zero

## Il motore

Una grande nave ha un motore diesel a due tempi alto come una palazzina, con 5-12 cilindri, che gira piano (circa 80-130 giri al minuto)
ed è attaccato direttamente all'elica. Lavora per settimane di fila.

L'aria fa questo giro: **filtro → turbosoffiante → refrigerante → cilindri → scarico → turbina**. La turbosoffiante usa i gas di scarico
per spingere altra aria nel motore. Il refrigerante la raffredda, perché l'aria fredda porta più ossigeno.

## Quanto beve

Il numero che conta è il **consumo specifico** (SFOC), in grammi di carburante per kilowattora: come i litri per 100 km. Un motore da
10.000 kW che usa 170 g/kWh brucia circa 41 tonnellate al giorno. Un solo grammo in più sono 0,24 tonnellate al giorno, circa 150 dollari
con il carburante a 640 $ la tonnellata.

## Perché non basta leggere il consumo

Un motore ai tropici consuma più che nel Mare del Nord anche se sta benissimo. Per questo si fanno due cose:

1. si **corregge alle condizioni ISO**, cioè si calcola quanto avrebbe consumato con aria e acqua a 25 °C;
2. si confronta con la **prova al banco**, le misure fatte in fabbrica a motore nuovo, allo stesso carico.

La differenza è lo spreco.

## Da dove viene lo spreco

| Che cosa succede | Come si vede |
|---|---|
| Refrigerante sporco | l'aria passa a fatica e resta calda |
| Turbina o compressore sporchi | la turbosoffiante spinge meno aria |
| Iniettore consumato | un solo cilindro ha i gas più caldi |
| Fasce consumate | un solo cilindro comprime meno |
| Iniezione in ritardo | pressione massima bassa su tutti i cilindri |
| Carena sporca | il motore sta bene ma la nave va più piano |
| Sensore sbagliato | il consumo sembra assurdo e tutto il resto è normale |

Oggi un tecnico esporta questi numeri in un foglio di calcolo e cerca la causa a mano. Navi li guarda tutti insieme.

## Le regolazioni

- **Pressione massima.** Più è alta, meno si consuma: circa 0,20-0,25 g/kWh per ogni bar. Oltre il limite si rovina il motore.
- **Rapporto di compressione** e **apertura della valvola di scarico**, sui motori a controllo elettronico. Effetti più piccoli.

Alzare la pressione aumenta anche gli **NOx**, i gas che fanno lo smog, e quelli hanno un limite di legge. Quindi la domanda giusta è:
qual è il consumo più basso **senza superare nessun limite?**

## L'ottimizzazione bayesiana con vincoli

È il campo di Enrico. Ogni prova su un motore costa tempo e ha un rischio, quindi se ne fanno poche. Il programma:

1. parte dalla regolazione di oggi, che è sicura;
2. costruisce una stima del consumo e dei limiti, sapendo quanto è incerta;
3. sceglie la prova che insegna di più, ma solo dove è quasi sicuro di stare nei limiti;
4. aggiorna la stima e ripete, finché provare ancora non serve.

In Navi le prove si fanno su un motore simulato. Il passo successivo, con dati veri, è farle a bordo.

## Quanto si risparmia davvero

L'IMO, l'agenzia dell'ONU per il mare, indica **1-3%** del carburante per la messa a punto del motore. Le sole regolazioni valgono di solito
1-4 g/kWh. Promettere di più, senza misure, non regge davanti a un armatore.

## Le parole del mestiere

VLSFO, HSFO, MGO: carburanti, dal più usato al più pulito e caro. **ETS**: chi tocca porti europei paga la CO₂. **ECA**: mari con limiti più
severi sullo zolfo, dal 2025 anche il Mediterraneo. **CII**: il voto da A a E che ogni nave riceve per la CO₂. **Direttore di macchina**: chi
comanda in sala macchine. Le altre sono nella pagina «Capire le navi».
