"""La fisica e la diagnosi, contro valori pubblicati e contro guasti messi apposta nel simulatore."""

import pytest

from app import models
from app.dati.guasti import SCHEDE
from app.tecnica import costi, simulatore
from app.servizi import analisi


def test_costo_tonnellata():
    imp = {**costi.PREDEFINITI}
    assert costi.costo_tonnellata("VLSFO", 0, imp) == pytest.approx(imp["prezzo_vlsfo"])
    assert costi.costo_tonnellata("VLSFO", 1, imp) > imp["prezzo_vlsfo"] + 250


@pytest.mark.parametrize("guasto", ["filtro_aria", "compressore_sporco", "turbina_sporca", "refrigerante_aria", "contropressione_alta", "anticipo_basso", "sensore_potenza"])
def test_ritrova_il_guasto(db, guasto):
    m = db.get(models.Nave, "levante").motore
    amb = {"t_aria": 31, "t_acqua": 24, "p_ambiente": 1011, "pci": 41200}
    giusti = 0
    for seme in range(10):
        m.simulazione = {**m.simulazione, "guasti": [{"codice": guasto, "intensita": 1.2}]}
        v, c = simulatore.misura(m, 0.7, {}, amb, seme)
        giusti += guasto in [t.guasto for t in analisi.analizza(m, v, c, 0.7, {})[1]]
    assert giusti >= 9, (SCHEDE[guasto].nome, giusti)


def test_motore_sano_nessun_allarme(db):
    m = db.get(models.Nave, "levante").motore
    m.simulazione = {**m.simulazione, "guasti": []}
    falsi = 0
    for seme in range(30):
        v, c = simulatore.misura(m, 0.65, {}, {"t_aria": 28, "t_acqua": 26, "p_ambiente": 1010, "pci": 42000}, seme)
        falsi += bool(analisi.analizza(m, v, c, 0.65, {})[1])
    assert falsi <= 1
