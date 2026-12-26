"""Le schede dei guasti: come si riconoscono, che cosa vogliono dire per chi non è un tecnico, come si rimedia.

`firma` dice quanto si sposta ogni grandezza con un guasto medio al 75% del carico. I segni vengono dai manuali; le grandezze sono in parte
ricavate dalle sensibilità pubblicate e in parte STIME DI PROGETTO (docs/FONTI.md): vanno tarate con i dati veri.
`frequenza` pesa la probabilità di partenza: oltre metà dei problemi reali sta nell'iniezione, circa il 12% nelle misure.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Scheda:
    codice: str
    nome: str
    semplice: str  # che cosa succede, senza parole tecniche
    perche_consuma: str
    controllo: str  # come esserne sicuri prima di intervenire
    rimedio: str
    dove: str
    durata: str
    urgenza: str
    firma: dict[str, float] = field(default_factory=dict)
    firma_cilindro: dict[str, float] | None = None  # solo per i guasti di un cilindro: {pmax, pcomp, t_scarico}
    frequenza: float = 0.05
    si_regola: bool = False  # si corregge con una regolazione, senza smontare niente
    famiglia: str = "motore"


_S = [
    Scheda("filtro_aria", "Filtro dell'aria sporco", "Il motore respira a fatica: il filtro davanti alla turbosoffiante è intasato.",
           "Con meno aria il carburante brucia peggio e i gas escono più caldi.", "Guardare i filtri e la perdita di pressione: oltre il 50% in più della prova al banco si puliscono.",
           "Lavare o cambiare i materassini del filtro.", "in mare", "1-2 ore", "entro una settimana",
           {"sfoc": 0.5, "pmax": -1, "pcomp": -1.5, "pscav": -0.03, "t_scarico": 6, "t_prima_turbina": 6, "t_dopo_turbina": 5, "giri_turbo": 0.5, "dp_filtro": 60, "indice": 0.3}, frequenza=0.06, famiglia="aria"),
    Scheda("compressore_sporco", "Compressore della turbosoffiante sporco", "La parte della turbosoffiante che spinge l'aria è incrostata e ne spinge meno.",
           "Arriva meno aria al motore: scende la pressione e si brucia peggio.", "Confrontare i giri e la pressione dell'aria prima e dopo un lavaggio.",
           "Lavare il compressore con acqua, a motore caldo e carico alto. Se non basta, aprire la turbosoffiante in porto.", "in mare", "mezz'ora", "entro una settimana",
           {"sfoc": 1.3, "pmax": -4, "pcomp": -5, "pscav": -0.12, "t_scarico": 12, "t_prima_turbina": 13, "t_dopo_turbina": 13, "giri_turbo": 1.2, "dt_refrigerante": 1, "contropressione": -6, "indice": 1}, frequenza=0.05, famiglia="aria"),
    Scheda("turbina_sporca", "Turbina della turbosoffiante sporca o consumata", "La parte della turbosoffiante mossa dai gas di scarico rende meno, quindi spinge meno aria nel motore.",
           "Il motore riceve meno aria e butta più calore nel fumaiolo.", "Guardare i giri della turbosoffiante: più bassi del normale con gas più caldi vuol dire turbina.",
           "Lavare la turbina a carico ridotto. Se non recupera, controllare l'anello degli ugelli in porto.", "in mare", "1-2 ore", "entro una settimana",
           {"sfoc": 2, "pmax": -5, "pcomp": -6, "pscav": -0.15, "t_scarico": 18, "t_prima_turbina": 20, "t_dopo_turbina": 20, "giri_turbo": -3, "dp_refrigerante": -7, "contropressione": -7, "indice": 1}, frequenza=0.07, famiglia="aria"),
    Scheda("refrigerante_aria", "Refrigerante dell'aria sporco (lato aria)", "Il radiatore che raffredda l'aria del motore è intasato: l'aria passa a fatica e resta calda.",
           "Aria più calda vuol dire meno ossigeno: il motore brucia più carburante per la stessa potenza.", "Perdita di pressione sul refrigerante: oltre il 50% in più della prova al banco va pulito.",
           "Lavaggio chimico del lato aria del refrigerante.", "in porto", "4-6 ore a motore fermo", "alla prossima sosta",
           {"sfoc": 0.8, "pmax": -1, "pcomp": -1, "pscav": -0.02, "t_scarico": 7, "t_prima_turbina": 8, "t_dopo_turbina": 6, "giri_turbo": 0.7, "dp_refrigerante": 80, "dt_refrigerante": 5, "indice": 0.5}, frequenza=0.08, famiglia="aria"),
    Scheda("refrigerante_acqua", "Poca acqua al refrigerante dell'aria", "L'acqua che dovrebbe raffreddare l'aria del motore non passa abbastanza, oppure i tubi sono incrostati.",
           "L'aria entra calda: ogni 10 °C in più costano circa 1 g/kWh.", "Perdita di pressione dell'aria normale ma aria calda: controllare valvole, filtri dell'acqua e pompa.",
           "Controllare valvole, filtri e pompa dell'acqua. Se non basta, pulire i tubi in porto.", "in mare", "1-3 ore", "entro una settimana",
           {"sfoc": 1, "pmax": 1, "pcomp": 2, "pscav": 0.06, "t_scarico": 5, "t_prima_turbina": 5, "t_dopo_turbina": 1, "giri_turbo": 1, "dt_refrigerante": 10, "indice": 0.5}, frequenza=0.05, famiglia="aria"),
    Scheda("contropressione_alta", "Scarico ostruito", "I gas fanno fatica a uscire: caldaia dei gas, lavafumi o tubi di scarico sono sporchi di fuliggine.",
           "La turbosoffiante lavora contro un tappo, spinge meno aria e il motore consuma di più.", "Misurare la perdita di pressione su caldaia e lavafumi separatamente. Limite MAN: 350 mmH₂O a piena potenza.",
           "Soffiare la fuliggine ogni giorno. Lavare la caldaia dei gas alla prima sosta.", "in mare", "1 ora", "entro pochi giorni: la fuliggine può prendere fuoco",
           {"sfoc": 1, "pmax": -1.7, "pcomp": -1.9, "pscav": -0.04, "t_scarico": 10, "t_prima_turbina": 12, "t_dopo_turbina": 10, "giri_turbo": -1, "contropressione": 130, "indice": 0.5}, frequenza=0.05, famiglia="scarico"),
    Scheda("anticipo_basso", "Combustione in ritardo su tutti i cilindri", "Il carburante viene iniettato un po' troppo tardi, quindi la spinta sul pistone è più debole del dovuto.",
           "Ogni bar di pressione massima che manca costa 0,20-0,25 g/kWh.", "Compressione normale ma pressione massima bassa su tutti i cilindri.",
           "Correggere la regolazione della pressione massima, restando nei limiti del motore e del fascicolo NOx.", "in mare", "pochi minuti", "appena c'è mare calmo",
           {"sfoc": 2.2, "pmax": -9, "t_scarico": 8, "t_prima_turbina": 8, "t_dopo_turbina": 5, "giri_turbo": 0.7, "indice": 1}, frequenza=0.16, si_regola=True, famiglia="iniezione"),
    Scheda("iniettori_consumati", "Iniettori consumati su tutti i cilindri", "Gli spruzzatori del carburante sono usurati: il getto è grosso e brucia male.",
           "Il carburante brucia tardi e in modo incompleto.", "Gas caldi su tutti i cilindri e pressione massima un po' bassa. Guardare le ore dall'ultima revisione.",
           "Sostituire gli iniettori con quelli revisionati.", "in porto", "1-2 ore per cilindro", "alla prossima sosta",
           {"sfoc": 2, "pmax": -4, "pscav": 0.03, "t_scarico": 17, "t_prima_turbina": 17, "t_dopo_turbina": 11, "giri_turbo": 1, "indice": 1}, frequenza=0.09, famiglia="iniezione"),
    Scheda("potere_calorifico", "Dato del carburante sbagliato", "Il motore sembra consumare di più, ma forse è il carburante che contiene meno energia di quanto scritto.",
           "Non è uno spreco vero: servono più grammi perché ogni grammo rende meno.", "Prendere il potere calorifico dal certificato del rifornimento e rifare il conto.",
           "Inserire il potere calorifico giusto.", "in mare", "pochi minuti", "prima di fare altri interventi",
           {"sfoc": 4, "indice": 2.4}, frequenza=0.05, famiglia="misura"),
    Scheda("sensore_potenza", "Misura della potenza sbagliata", "Il motore sta bene: è lo strumento che misura la potenza a dare un numero sbagliato.",
           "Il consumo calcolato sembra alto, ma temperature, pressioni e turbosoffiante sono normali.", "Azzerare il torsiometro sull'albero e rifare la misura.",
           "Azzerare e tarare il torsiometro. Non intervenire sul motore finché il dato non è affidabile.", "in mare", "1-2 ore", "subito: gli altri numeri dipendono da questo",
           {"sfoc": 6}, frequenza=0.07, famiglia="misura"),
    # Guasti di un solo cilindro
    Scheda("iniettore", "Iniettore consumato", "Lo spruzzatore del carburante di questo cilindro è usurato: brucia male e i gas escono troppo caldi.",
           "Quel cilindro fa meno lavoro con lo stesso carburante e gli altri devono compensare.", "Gas caldi e pressione massima bassa solo su questo cilindro, con compressione normale.",
           "Sostituire l'iniettore del cilindro con uno revisionato.", "in porto", "1-2 ore", "alla prossima sosta",
           {"sfoc": 0.4}, {"pmax": -5, "pcomp": 0, "t_scarico": 30}, frequenza=0.10, famiglia="iniezione"),
    Scheda("iniettore_bloccato", "Iniettore parzialmente otturato", "A questo cilindro arriva meno carburante: lavora meno degli altri, che devono compensare.",
           "Il motore è sbilanciato e gli altri cilindri lavorano fuori dal loro punto migliore.", "Gas più freddi degli altri e pressione massima bassa solo su questo cilindro.",
           "Sostituire l'iniettore del cilindro e controllare la pompa.", "in porto", "1-2 ore", "alla prossima sosta",
           {"sfoc": 0.4}, {"pmax": -6, "pcomp": 0, "t_scarico": -35}, frequenza=0.05, famiglia="iniezione"),
    Scheda("valvola_scarico", "Valvola di scarico che perde", "La valvola di questo cilindro non chiude bene: una parte della spinta scappa nel fumaiolo.",
           "Si perde pressione prima che spinga il pistone.", "Compressione bassa e gas molto caldi sullo stesso cilindro; a basso carico si sente soffiare.",
           "Sostituire la valvola con quella di riserva.", "in porto", "3-6 ore", "presto: la bruciatura peggiora in fretta",
           {"sfoc": 0.8}, {"pmax": -8, "pcomp": -5, "t_scarico": 40}, frequenza=0.04, famiglia="cilindro"),
    Scheda("fasce_consumate", "Fasce del pistone consumate", "Gli anelli che sigillano il pistone di questo cilindro sono usurati: la pressione sfugge verso il basso.",
           "Si perde compressione, quindi il carburante rende meno.", "Compressione e pressione massima basse, gas solo un po' più caldi. Conferma: ispezione dalle luci di lavaggio.",
           "Ispezionare dalle luci e, se confermato, sostituire le fasce.", "in porto", "10-18 ore", "da programmare al prossimo porto lungo",
           {"sfoc": 0.6}, {"pmax": -6, "pcomp": -6, "t_scarico": 14}, frequenza=0.04, famiglia="cilindro"),
    Scheda("cilindro_sbilanciato", "Cilindro sbilanciato", "Questo cilindro spinge meno degli altri, ma non sembra guasto: è la sua regolazione.",
           "I cilindri dovrebbero stare entro 3 bar fra loro.", "Pressione massima fuori di oltre 3 bar, con compressione e temperatura normali.",
           "Bilanciare la regolazione di quel cilindro.", "in mare", "pochi minuti", "appena c'è mare calmo",
           {"sfoc": 0.2}, {"pmax": -6, "pcomp": 0, "t_scarico": 4}, frequenza=0.05, si_regola=True, famiglia="iniezione"),
    Scheda("sensore_temperatura", "Termometro del cilindro sbagliato", "Le pressioni di questo cilindro sono normali: probabilmente è il termometro a sbagliare.",
           "Non è uno spreco: è un dato da non considerare.", "Scambiare il termometro con quello di un cilindro vicino e vedere se l'errore lo segue.",
           "Sostituire il termometro.", "in mare", "meno di un'ora", "con la manutenzione ordinaria",
           {}, {"pmax": 0, "pcomp": 0, "t_scarico": -60}, frequenza=0.03, famiglia="misura"),
    # Fuori dal motore
    Scheda("carena_sporca", "Carena sporca", "Alghe e incrostazioni sullo scafo frenano la nave: il motore sta bene, ma deve spingere di più.",
           "Serve più potenza per la stessa velocità, quindi più carburante al giorno.", "Velocità che cala a parità di potenza, giorno dopo giorno. Conferma: ispezione con i sommozzatori.",
           "Pulire la carena e lucidare l'elica.", "in porto", "1-3 giorni", "al prossimo porto dove si può fare",
           {}, frequenza=0.0, famiglia="scafo"),
]
SCHEDE: dict[str, Scheda] = {s.codice: s for s in _S}
DI_MOTORE = [s for s in _S if s.firma_cilindro is None and s.frequenza > 0]
DI_CILINDRO = [s for s in _S if s.firma_cilindro is not None]
