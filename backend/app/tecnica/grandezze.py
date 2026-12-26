"""Le grandezze lette sul motore: nome per le persone, unità, decimali e quanto può sbagliare una misura normale.

`sigma` è una deviazione standard che comprende l'errore dello strumento, la correzione ISO e la differenza fra motori uguali. È una
stima di progetto: sotto 2 sigma uno scostamento non significa niente.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Grandezza:
    chiave: str
    nome: str
    unita: str
    decimali: int
    sigma: float
    spiegazione: str
    relativa: bool = False  # lo scostamento è in percento


_ELENCO = [
    Grandezza("sfoc", "Consumo specifico", "g/kWh", 1, 1.0, "Grammi di carburante per ogni kilowattora: più è basso, meglio è."),
    Grandezza("pmax", "Pressione massima", "bar", 1, 1.3, "Il picco di pressione quando il carburante brucia. Se è bassa si spreca energia."),
    Grandezza("pcomp", "Pressione di compressione", "bar", 1, 1.3, "La pressione dell'aria schiacciata dal pistone, prima che bruci il carburante."),
    Grandezza("pscav", "Pressione dell'aria di lavaggio", "bar", 2, 0.035, "L'aria che la turbosoffiante spinge nel motore."),
    Grandezza("t_scarico", "Temperatura dei gas dopo le valvole", "°C", 0, 5.0, "Quanto sono caldi i gas che escono dai cilindri."),
    Grandezza("t_prima_turbina", "Temperatura dei gas prima della turbina", "°C", 0, 5.5, "Quanto sono caldi i gas che entrano nella turbosoffiante."),
    Grandezza("t_dopo_turbina", "Temperatura dei gas dopo la turbina", "°C", 0, 4.5, "Quanto calore resta nei gas dopo la turbosoffiante."),
    Grandezza("giri_turbo", "Giri della turbosoffiante", "%", 1, 0.7, "Quanto gira veloce la turbosoffiante rispetto al motore da nuovo.", True),
    Grandezza("dp_refrigerante", "Perdita di pressione nel refrigerante dell'aria", "mmH₂O", 0, 13.0, "Quanta fatica fa l'aria a passare nel refrigerante. Se sale, è sporco."),
    Grandezza("dp_filtro", "Perdita di pressione nel filtro dell'aria", "mmH₂O", 0, 10.0, "Quanta fatica fa l'aria a passare nel filtro. Se sale, è sporco."),
    Grandezza("dt_refrigerante", "Scarto fra aria raffreddata e acqua", "°C", 1, 1.2, "Se cresce, il refrigerante non toglie più abbastanza calore all'aria."),
    Grandezza("contropressione", "Contropressione allo scarico", "mmH₂O", 0, 16.0, "Quanta resistenza trovano i gas a uscire dal fumaiolo."),
    Grandezza("indice", "Indice del combustibile", "%", 1, 0.9, "Quanto carburante chiedono le pompe a parità di potenza.", True),
]
GRANDEZZE: dict[str, Grandezza] = {g.chiave: g for g in _ELENCO}
CANALI = tuple(GRANDEZZE)

# Valori letti a bordo che servono all'analisi ma non sono confrontati da soli con la prova al banco
AMBIENTE = {
    "t_aria": ("Aria aspirata", "°C"),
    "t_acqua": ("Acqua al refrigerante dell'aria", "°C"),
    "p_ambiente": ("Pressione dell'aria esterna", "mbar"),
    "pci": ("Potere calorifico del carburante", "kJ/kg"),
}
