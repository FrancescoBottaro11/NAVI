# Da dove vengono i numeri

**Come leggerlo.** La ricerca è del dicembre 2026. La maggior parte dei documenti è stata letta come **estratti trovati dai motori di
ricerca, non aprendo il documento intero**, e diversi manuali sono copie non ufficiali. Prima di una prova su un motore vero ogni valore va
controllato sul manuale di quel motore.

- **Trovato**: il valore compare in un estratto attribuito alla fonte indicata.
- **Stima**: ragionamento tecnico, nessuna fonte. Da tarare su misure vere.

## Correzione ISO (`tecnica/iso.py`)

| Che cosa | Valore | Stato |
|---|---|---|
| Riferimento | aria 25 °C, acqua 25 °C, 1000 mbar, 42.700 kJ/kg | Trovato, [guida MAN S60MC-C8](https://engine.od.ua/ufiles/MAN-S60mc-c8.pdf) |
| Pmax, Pcomp, Pscav, gas dopo le valvole | coefficienti per °C di aria e acqua | Trovato, [manuale Mitsui MAN B&W](https://www.scribd.com/document/951898228/MITSUI-MAN-B-W-Main-Engine-Operation-and-Data-VOL-1-M1-1), [6S60MC 706](https://www.scribd.com/document/369705582/MAN-B-W-6S60MC-706) |
| Consumo | +0,71% per +10 °C di aria, +0,41% per +10 °C di acqua, −0,05% per +10 mbar | Trovato, [guida MAN S60MC-C8](https://engine.od.ua/ufiles/MAN-S60mc-c8.pdf) |
| Gas dopo la turbina | 1,6 °C per °C di aria, 0,1 per °C di acqua | Trovato, stessa guida |
| Gas prima della turbina, motori WinGD | stessi coefficienti dei gas dopo le valvole, stessi di MAN | Stima |

## Diagnosi (`dati/guasti.py`)

| Che cosa | Valore | Stato |
|---|---|---|
| 1 bar di pressione massima in meno | +0,20-0,25 g/kWh | Trovato, [MAN PMI](https://man-es.com/docs/default-source/document-sync/what-is-pmi-vit-pmi-autotuning-eng.pdf), [ABS](https://ww2.eagle.org/content/dam/eagle/advisories-and-debriefs/ABS_Energy_Efficiency_Advisory.pdf) |
| Rendimento della turbosoffiante da 67 a 64% | +2 g/kWh | Trovato, [guida S60MC6](https://engine.od.ua/ufiles/MAN-S60mc6.pdf) |
| Acqua del refrigerante +10 °C | +1,0 g/kWh | Trovato, [MAN 5510-0074](https://www.man-es.com/docs/default-source/marine/tools/5510-0074-03.pdf) |
| Cilindri equilibrati | Pmax e Pcomp entro ±3 bar dalla media | Trovato, [queseas](https://www.queseas.com/t/rules-for-the-proper-evaluation-of-m-e-performance-two-stroke-man-es/663) |
| **Quanto ogni guasto sposta ogni valore** | tutta la tabella delle firme | **Stima** |
| **Incertezza delle misure, frequenza dei guasti, durata dei lavori** | | **Stima** |

La percentuale di sicurezza vale dentro questo modello. Le prove del programma usano un simulatore costruito con le stesse firme: dicono che
il calcolo è giusto, non quanto è bravo su motori veri.

## Regolazioni e limiti (`tecnica/gemello.py`)

| Che cosa | Valore | Stato |
|---|---|---|
| Campo del pannello per la pressione massima | ±20 bar (Navi si ferma a −6 / +12) | Trovato, [MOP Description](https://www.scribd.com/document/749352579/MOP-Description-1008) |
| Pmax − Pcomp | 40 bar, 50 sui motori ME-C10.6 | Trovato, [circolare Hitachi](https://hzme.hitachizosen.co.jp/sitekanri/media/2023/09/HSD-B17101-R1J.pdf) |
| Giri della turbosoffiante | allarme a 0,97 del massimo | Trovato, [WinGD X92](https://www.wingd.com/en/documents/x92/usual-values-and-safeguard-settings/) |
| Limiti NOx | Tier I 17,0, Tier II 14,4, Tier III 3,4 g/kWh sotto i 130 giri | Trovato, [DieselNet](https://dieselnet.com/standards/inter/imo.php) |
| NOx, temperatura, compressione, apertura della valvola di scarico per ogni unità di regolazione | | **Stima** |

**Importante.** A bordo comanda il **Technical File NOx** del motore: una regolazione può essere possibile dal pannello e non permessa dal
certificato. Ogni modifica si scrive nel registro dei parametri del motore
([Codice tecnico NOx](https://www.liscr.com/marketing/liscr/media/liscr/online%20library/maritime/nox-technical-code-2008,-as-amended.pdf)).
Navi non conosce quel documento finché qualcuno non inserisce i suoi limiti.

## Ottimizzazione bayesiana con vincoli (`tecnica/ottimizza.py`)

Metodo: processi gaussiani per consumo e limiti, miglioramento atteso pesato con la probabilità di rispettare i vincoli, prove solo vicino a
punti già sicuri. Lavori vicini al nostro caso:
[Vlaswinkel, Antunes, Willems](https://arxiv.org/abs/2503.20493), calibrazione di un motore con limiti di pressione, in simulazione;
[ottimizzazione sicura a passi limitati sugli acceleratori del PSI](https://arxiv.org/html/2203.13968), su macchine vere.

Il lavoro di Enrico al CNRS non è stato trovato, quindi qui **non è usato né citato**. Da chiedere: DOI o PDF, nucleo del processo gaussiano,
funzione di acquisizione, come tratta i vincoli. Sono i tre punti da sostituire in `ottimizza.py` e `processo.py`.

## Soldi e norme (`tecnica/costi.py`)

| Che cosa | Valore | Stato |
|---|---|---|
| Carburanti, Rotterdam, 24 dicembre 2026 | VLSFO 641,5, HSFO 562,5, MGO 987,5 $/t | Trovato, [Ship & Bunker](https://shipandbunker.com/prices) |
| GNL, Rotterdam, 18 dicembre 2026 | 1279 $/t | Trovato, [Engine](https://www.engine.online/news/recap-2026-gulf-war-nearly-triples-lng-bunker-prices-before-late-year-retreat-85af) |
| CO₂ europea | 89,75 €/t | Trovato, [ICE](https://www.ice.com/products/197/EUA-Futures/data) |
| Cambio | 1,0695 $ per € | Trovato, [BCE](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) |
| Navi e mercato europeo della CO₂ | 100% fra porti UE, 50% da o verso l'UE | Trovato, [Commissione europea](https://climate.ec.europa.eu/areas-action/transport-decarbonisation/reducing-emissions-shipping-sector/faq-maritime-transport-eu-emissions-trading-system-ets_en) |
| Voto CII | formula e soglie | Trovato, [MEPC.353(78)](https://wwwcdn.imo.org/localresources/en/KnowledgeCentre/IndexofIMOResolutions/MEPCDocuments/MEPC.353(78).pdf) |
| Tassa mondiale dell'IMO | non approvata: costo zero | Trovato, [DNV](https://www.dnv.com/news/2026/imo-mepc-85-outline-for-an-adjusted-ghg-framework/) |

I prezzi non si aggiornano da soli: si cambiano nelle Impostazioni o in chat.

## Le frasi del pitch

| Frase | Che cosa si può dire |
|---|---|
| «Record $220B on fuel this year» | È una **proiezione** di Clarksons ([Ship & Bunker](https://shipandbunker.com/news/am/146068-ibia-2026-clarksons-research-sees-record-220-billion-bunker-bill-in-2026-as-ton-miles-rise)) |
| «12,000 engines on 3,000 ships» | Lo dichiara **Accelleron** stessa ([pagina](https://accelleron.com/digital-solutions/tekomar-xpert-engine)). È l'uso totale, non il numero di clienti che pagano |
| Quanto si risparmia | **1-3%** del carburante ([IMO GreenVoyage2050](https://greenvoyage2050.imo.org/technology/engine-performance-optimization-automatic/)); 1-4 g/kWh dalle sole regolazioni |
| Da non usare | medie del 3-4% e i «45.000 $» di GESCO: le pagine di Accelleron si contraddicono |

Concorrente più vicino per la chat: [EngineMaster](https://github.com/enginemasterai-ux/marine-two-stroke-diagnostics). I grandi (Accelleron,
MAN, WinGD, Propulsion Analytics) hanno i dati e la fiducia degli armatori; non ho trovato un ottimizzatore bayesiano pubblico per
regolare i motori a bordo.
